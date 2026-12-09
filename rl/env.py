"""Gymnasium environment around ``core.Game``.

The learner controls one random snake; the 15 others are opponents. Each opponent
is either a scripted bot or a frozen snapshot of the policy being trained
(self-play): the more the policy improves, the stronger its opponents become.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import gymnasium as gym
import numpy as np

from core.config import Config
from core.game import Game
from rl.bots import ScriptedBot
from rl.observation import N_ACTIONS, OBS_DIM, action_to_turn, encode
from rl.policy import NumpyPolicy


@dataclass(frozen=True, slots=True)
class Rewards:
    """Reward weights.

    Attributes:
        alive (float): Reward for every tick survived.
        kill (float): Reward for each enemy killed by running into our body.
        outlive (float): Reward each time an enemy dies while we are alive.
        death (float): Reward (penalty) when the learner dies.
        win (float): Reward for being the last snake alive.
    """

    alive: float = 0.002
    kill: float = 1.0
    outlive: float = 0.1
    death: float = -1.0
    win: float = 3.0


def survival_rank(state, index: int) -> int:
    """Rank of a snake: 1 for the last survivor, ties share the best rank.

    Args:
        state (GameState): Final (or current) state.
        index (int): Snake whose rank is wanted.

    Returns:
        int: ``1 + number of snakes that survived strictly longer``.
    """
    survival = np.where(state.alive, np.iinfo(np.int32).max, state.death_tick)
    return int(1 + (survival > survival[index]).sum())


class OpponentPool:
    """Snapshots of past policies, read from a directory and cached in memory.

    Args:
        snapshot_dir (str | Path | None): Directory of ``.npz`` snapshots, or None
            to only play against scripted bots.
    """

    def __init__(self, snapshot_dir: str | Path | None) -> None:
        self.dir = Path(snapshot_dir) if snapshot_dir else None
        self._cache: dict[Path, NumpyPolicy] = {}

    def sample(self, rng: np.random.Generator) -> NumpyPolicy | None:
        """Pick a snapshot: the latest one half of the time, any past one otherwise.

        Playing against older versions too avoids forgetting how to beat them.

        Args:
            rng (np.random.Generator): Random generator.

        Returns:
            NumpyPolicy | None: A snapshot, or None if there is none yet.
        """
        if self.dir is None or not self.dir.is_dir():
            return None
        files = sorted(self.dir.glob("*.npz"))
        if not files:
            return None
        path = files[-1] if rng.random() < 0.5 else files[rng.integers(len(files))]
        if path not in self._cache:
            try:
                self._cache[path] = NumpyPolicy(path, deterministic=False, rng=rng)
            except (OSError, ValueError, KeyError):  # file being written
                return None
        return self._cache[path]


class SlitherEnv(gym.Env):
    """One learner snake against scripted bots and past policies.

    Args:
        config (Config | None, optional): Game parameters. Defaults to ``Config()``.
        rewards (Rewards | None, optional): Reward weights. Defaults to ``Rewards()``.
        snapshot_dir (str | Path | None, optional): Self-play snapshots directory.
        selfplay_prob (float, optional): Probability for each opponent to be a
            snapshot rather than a scripted bot. Defaults to 0.0.
    """

    metadata: ClassVar[dict] = {"render_modes": []}

    def __init__(
        self,
        config: Config | None = None,
        rewards: Rewards | None = None,
        snapshot_dir: str | Path | None = None,
        selfplay_prob: float = 0.0,
    ) -> None:
        self.config = config or Config()
        self.rewards = rewards or Rewards()
        self.pool = OpponentPool(snapshot_dir)
        self.selfplay_prob = selfplay_prob
        self.observation_space = gym.spaces.Box(-2.0, 2.0, (OBS_DIM,), np.float32)
        self.action_space = gym.spaces.Discrete(N_ACTIONS)

    def set_selfplay_prob(self, prob: float) -> None:
        """Change the share of self-play opponents, from the next episode on.

        Args:
            prob (float): New probability, in ``[0, 1]``.
        """
        self.selfplay_prob = prob

    def reset(self, *, seed: int | None = None, options: dict | None = None):
        """Start a new game with fresh opponents.

        Returns:
            tuple[np.ndarray, dict]: Learner observation and an empty info dict.
        """
        super().reset(seed=seed)
        n = self.config.n_snakes
        self.game = Game(self.config, seed=int(self.np_random.integers(2**31 - 1)))
        self.me = int(self.np_random.integers(n))
        self.scripted = ScriptedBot(n, self.np_random)

        # Group opponents by controller so each one runs a single batched forward.
        self.controllers: dict[int, tuple[NumpyPolicy, list[int]]] = {}
        scripted_idx = []
        for i in range(n):
            if i == self.me:
                continue
            policy = None
            if self.np_random.random() < self.selfplay_prob:
                policy = self.pool.sample(self.np_random)
            if policy is None:
                scripted_idx.append(i)
            else:
                self.controllers.setdefault(id(policy), (policy, []))[1].append(i)
        self.scripted_idx = np.array(scripted_idx, dtype=np.int64)

        self.obs = encode(self.game.state, self.config)
        return self.obs[self.me], {}

    def _opponent_actions(self) -> np.ndarray:
        actions = np.ones(self.config.n_snakes, dtype=np.int64)
        if len(self.scripted_idx):
            actions[self.scripted_idx] = self.scripted.act(self.obs)[self.scripted_idx]
        for policy, idx in self.controllers.values():
            actions[idx] = policy.act(self.obs[idx])
        return actions

    def step(self, action: int):
        """Play one tick.

        Args:
            action (int): Learner action in ``{0, 1, 2}``.

        Returns:
            tuple: ``(obs, reward, terminated, truncated, info)``. ``info`` holds
            ``win``, ``kills``, ``rank`` and ``ticks`` at the end of an episode.
        """
        state = self.game.state
        alive_before = int(state.alive.sum())
        kills_before = int(state.kills[self.me])

        actions = self._opponent_actions()
        actions[self.me] = action
        self.game.step(action_to_turn(actions, self.config))
        state = self.game.state

        r = self.rewards
        alive = bool(state.alive[self.me])
        n_alive = int(state.alive.sum())
        reward = r.kill * (int(state.kills[self.me]) - kills_before)
        won = alive and n_alive == 1
        if alive:
            reward += r.alive + r.outlive * (alive_before - n_alive)
            if won:
                reward += r.win
        else:
            reward += r.death

        terminated = not alive or won
        truncated = not terminated and self.game.is_over()
        self.obs = encode(state, self.config)

        info = {}
        if terminated or truncated:
            info = {
                "win": float(won),
                "kills": int(state.kills[self.me]),
                "rank": survival_rank(state, self.me),
                "ticks": state.tick,
            }
        return self.obs[self.me], float(reward), terminated, truncated, info
