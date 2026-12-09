"""Train the Slither Royale policy with PPO, first against scripted bots, then self-play.

    python -m rl.train --timesteps 10_000_000

Everything goes to ``rl/runs/<run name>/``:

- ``tb/``: TensorBoard logs (``tensorboard --logdir rl/runs``),
- ``checkpoints/``: SB3 ``.zip`` checkpoints, to resume with ``--resume``,
- ``snapshots/``: past policies used as self-play opponents,
- ``best.npz``: policy with the best evaluation against scripted bots,
- ``final.zip`` and ``final.npz``: policy at the end of training.

Copy ``best.npz`` to ``rl/models/policy.npz`` to use it in the game.
"""

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, CallbackList, CheckpointCallback
from stable_baselines3.common.env_util import make_vec_env
from stable_baselines3.common.vec_env import SubprocVecEnv

from rl.env import SlitherEnv
from rl.evaluate import evaluate
from rl.export import export
from rl.policy import NumpyPolicy

RUNS_DIR = Path(__file__).resolve().parent / "runs"
EPISODE_KEYS = ("win", "kills", "rank", "ticks")


class EpisodeStatsCallback(BaseCallback):
    """Log the mean win rate, kills, rank and length of recent training episodes."""

    def _on_step(self) -> bool:
        return True

    def _on_rollout_end(self) -> None:
        episodes = [e for e in self.model.ep_info_buffer if "win" in e]
        for key in EPISODE_KEYS:
            if episodes:
                self.logger.record(f"episode/{key}", np.mean([e[key] for e in episodes]))


class SelfPlayCallback(BaseCallback):
    """Save snapshots of the policy and switch opponents to self-play.

    Args:
        snapshot_dir (Path): Where opponent snapshots are written.
        snapshot_every (int): Steps between two snapshots.
        selfplay_start (int): Step from which opponents may be snapshots.
        selfplay_prob (float): Probability for each opponent to be a snapshot.
    """

    def __init__(
        self, snapshot_dir: Path, snapshot_every: int, selfplay_start: int, selfplay_prob: float
    ) -> None:
        super().__init__()
        self.snapshot_dir = snapshot_dir
        self.snapshot_every = snapshot_every
        self.selfplay_start = selfplay_start
        self.selfplay_prob = selfplay_prob
        self.last_snapshot = 0
        self.enabled = False

    def _on_step(self) -> bool:
        if self.num_timesteps - self.last_snapshot >= self.snapshot_every:
            self.last_snapshot = self.num_timesteps
            export(self.model, self.snapshot_dir / f"{self.num_timesteps:012d}.npz")
        if not self.enabled and self.num_timesteps >= self.selfplay_start:
            self.enabled = True
            export(self.model, self.snapshot_dir / f"{self.num_timesteps:012d}.npz")
            self.training_env.env_method("set_selfplay_prob", self.selfplay_prob)
            print(f"[self-play] enabled at step {self.num_timesteps}", flush=True)
        self.logger.record("selfplay/enabled", float(self.enabled))
        return True


class ScriptedEvalCallback(BaseCallback):
    """Evaluate the policy against scripted bots and keep the best one.

    Args:
        run_dir (Path): Run directory; ``best.npz`` is written there.
        eval_every (int): Steps between two evaluations.
        games (int): Games per evaluation.
    """

    def __init__(self, run_dir: Path, eval_every: int, games: int) -> None:
        super().__init__()
        self.run_dir = run_dir
        self.eval_every = eval_every
        self.games = games
        self.last_eval = 0
        self.best = (-1.0, 0.0)

    def _on_step(self) -> bool:
        if self.num_timesteps - self.last_eval < self.eval_every:
            return True
        self.last_eval = self.num_timesteps
        latest = export(self.model, self.run_dir / "latest.npz")
        start = time.perf_counter()
        result = evaluate(NumpyPolicy(latest), games=self.games, seed=1_000_000)
        self.logger.record("eval/win_rate", result.win_rate)
        self.logger.record("eval/mean_rank", result.mean_rank)
        self.logger.record("eval/mean_kills", result.mean_kills)
        self.logger.record("eval/mean_survival", result.mean_survival)
        score = (result.win_rate, -result.mean_rank)
        if score > self.best:
            self.best = score
            shutil.copy(latest, self.run_dir / "best.npz")
        print(
            f"[eval {self.num_timesteps:>10,}] win {result.win_rate:5.1%}  "
            f"rank {result.mean_rank:5.2f}  kills {result.mean_kills:4.2f}  "
            f"survival {result.mean_survival:5.0f}  ({time.perf_counter() - start:.0f}s)",
            flush=True,
        )
        return True


def parse_args() -> argparse.Namespace:
    """Read the command line."""
    p = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--timesteps", type=int, default=10_000_000, help="total environment steps")
    p.add_argument("--run-name", default=time.strftime("ppo_%Y%m%d_%H%M%S"))
    p.add_argument("--resume", type=Path, default=None, help="SB3 .zip checkpoint to resume")
    p.add_argument("--n-envs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--torch-threads", type=int, default=1,
        help="PyTorch threads; the network is tiny, more threads only steal CPU from the envs",
    )
    # PPO: each update collects n_envs * n_steps steps, then does n_epochs passes
    # over them in minibatches of batch_size.
    p.add_argument("--n-steps", type=int, default=1024, help="steps per env per update")
    p.add_argument("--batch-size", type=int, default=4096)
    p.add_argument("--n-epochs", type=int, default=10, help="passes over each rollout")
    p.add_argument("--lr", type=float, default=3e-4, help="initial learning rate (linear decay)")
    p.add_argument("--gamma", type=float, default=0.995)
    p.add_argument("--gae-lambda", type=float, default=0.95)
    p.add_argument("--clip-range", type=float, default=0.2)
    p.add_argument("--ent-coef", type=float, default=0.01)
    p.add_argument("--net", type=int, nargs="+", default=[128, 128], help="hidden layers")
    # Self-play
    p.add_argument("--selfplay-start", type=int, default=2_000_000)
    p.add_argument("--selfplay-prob", type=float, default=0.7)
    p.add_argument("--snapshot-every", type=int, default=500_000)
    # Evaluation and checkpoints
    p.add_argument("--eval-every", type=int, default=500_000)
    p.add_argument("--eval-games", type=int, default=20)
    p.add_argument("--checkpoint-every", type=int, default=1_000_000)
    return p.parse_args()


def main() -> None:
    """Build the environments and the model, then train."""
    args = parse_args()
    torch.set_num_threads(args.torch_threads)
    run_dir = RUNS_DIR / args.run_name
    snapshot_dir = run_dir / "snapshots"
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    env = make_vec_env(
        SlitherEnv,
        n_envs=args.n_envs,
        seed=args.seed,
        vec_env_cls=SubprocVecEnv if args.n_envs > 1 else None,
        env_kwargs={"snapshot_dir": snapshot_dir},
        monitor_kwargs={"info_keywords": EPISODE_KEYS},
        # fork shares PyTorch's memory with the workers instead of importing it again
        # in each of them; it is only safe on Linux (Colab included).
        vec_env_kwargs=(
            {"start_method": "fork"} if sys.platform == "linux" and args.n_envs > 1 else None
        ),
    )

    if args.resume:
        model = PPO.load(args.resume, env=env, device="cpu", tensorboard_log=str(run_dir / "tb"))
    else:
        lr = args.lr
        model = PPO(
            "MlpPolicy",
            env,
            learning_rate=lambda progress: lr * progress,
            n_steps=args.n_steps,
            batch_size=args.batch_size,
            n_epochs=args.n_epochs,
            gamma=args.gamma,
            gae_lambda=args.gae_lambda,
            clip_range=args.clip_range,
            ent_coef=args.ent_coef,
            policy_kwargs={
                "net_arch": {"pi": args.net, "vf": args.net},
                "activation_fn": torch.nn.Tanh,
            },
            tensorboard_log=str(run_dir / "tb"),
            seed=args.seed,
            device="cpu",
            verbose=1,
        )

    steps_per_env = max(1, args.checkpoint_every // args.n_envs)
    callbacks = CallbackList(
        [
            EpisodeStatsCallback(),
            SelfPlayCallback(
                snapshot_dir, args.snapshot_every, args.selfplay_start, args.selfplay_prob
            ),
            ScriptedEvalCallback(run_dir, args.eval_every, args.eval_games),
            CheckpointCallback(steps_per_env, str(run_dir / "checkpoints"), name_prefix="ppo"),
        ]
    )
    print(f"Run directory: {run_dir}")
    try:
        model.learn(
            total_timesteps=args.timesteps,
            callback=callbacks,
            tb_log_name="ppo",
            reset_num_timesteps=args.resume is None,
        )
    finally:
        model.save(run_dir / "final.zip")
        export(model, run_dir / "final.npz")
        env.close()
    print(f"Done. Use the best policy in the game with:\n  cp {run_dir}/best.npz rl/models/policy.npz")


if __name__ == "__main__":
    main()
