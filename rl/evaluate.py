"""Evaluate a policy against the scripted bots.

NumPy only, so it also runs without the training dependencies::

    python -m rl.evaluate --policy rl/models/policy.npz --games 50
"""

import argparse
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core.config import Config
from core.game import Game
from rl.bots import ScriptedBot
from rl.observation import action_to_turn, encode
from rl.policy import NumpyPolicy


@dataclass(slots=True)
class EvalResult:
    """Average results of the evaluated snakes.

    Attributes:
        games (int): Number of games played.
        n_policy (int): Snakes controlled by the policy in each game.
        win_rate (float): Share of games won by a policy snake.
        mean_rank (float): Mean final rank of policy snakes (1 = winner).
        mean_kills (float): Mean kills per policy snake.
        mean_survival (float): Mean ticks survived per policy snake.
    """

    games: int
    n_policy: int
    win_rate: float
    mean_rank: float
    mean_kills: float
    mean_survival: float

    @property
    def baseline_win_rate(self) -> float:
        """Win rate expected if the policy were as good as a scripted bot."""
        return self.n_policy / Config().n_snakes

    def __str__(self) -> str:
        return (
            f"{self.games} games, {self.n_policy} policy snake(s) vs scripted bots\n"
            f"  win rate      {self.win_rate:6.1%}   (scripted level: "
            f"{self.baseline_win_rate:.1%})\n"
            f"  mean rank     {self.mean_rank:6.2f}   (scripted level: "
            f"{(Config().n_snakes + 1) / 2:.1f})\n"
            f"  mean kills    {self.mean_kills:6.2f}\n"
            f"  mean survival {self.mean_survival:6.0f} ticks"
        )


def evaluate(
    policy: NumpyPolicy | ScriptedBot,
    games: int = 20,
    n_policy: int = 1,
    config: Config | None = None,
    seed: int = 0,
) -> EvalResult:
    """Play full games with ``n_policy`` snakes driven by ``policy``.

    Args:
        policy (NumpyPolicy | ScriptedBot): Controller to evaluate.
        games (int, optional): Number of games. Defaults to 20.
        n_policy (int, optional): Policy snakes per game, the rest are scripted
            bots. Defaults to 1.
        config (Config | None, optional): Game parameters. Defaults to ``Config()``.
        seed (int, optional): Seed of the first game. Defaults to 0.

    Returns:
        EvalResult: Averages over all games and policy snakes.
    """
    config = config or Config()
    rng = np.random.default_rng(seed)
    wins, ranks, kills, survival = 0, [], [], []
    for g in range(games):
        game = Game(config, seed=seed + g)
        mine = rng.choice(config.n_snakes, size=n_policy, replace=False)
        scripted = ScriptedBot(config.n_snakes, rng)
        while not game.is_over():
            obs = encode(game.state, config)
            actions = scripted.act(obs)
            if not isinstance(policy, ScriptedBot):
                actions[mine] = policy.act(obs[mine])
            game.step(action_to_turn(actions, config))
        state = game.state
        wins += int(state.alive[mine].any() and state.alive.sum() == 1)
        alive_time = np.where(state.alive, np.iinfo(np.int32).max, state.death_tick)
        for i in mine:
            ranks.append(1 + (alive_time > alive_time[i]).sum())
            kills.append(state.kills[i])
            survival.append(state.tick if state.alive[i] else state.death_tick[i])
    return EvalResult(
        games=games,
        n_policy=n_policy,
        win_rate=wins / games,
        mean_rank=float(np.mean(ranks)),
        mean_kills=float(np.mean(kills)),
        mean_survival=float(np.mean(survival)),
    )


def main() -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--policy", type=Path, default=None, help="npz weights (default: scripted)")
    parser.add_argument("--games", type=int, default=50)
    parser.add_argument("--n-policy", type=int, default=1, help="policy snakes per game")
    parser.add_argument("--seed", type=int, default=10_000)
    args = parser.parse_args()

    n = Config().n_snakes
    policy = NumpyPolicy(args.policy) if args.policy else ScriptedBot(n)
    start = time.perf_counter()
    result = evaluate(policy, args.games, args.n_policy, seed=args.seed)
    print(f"{args.policy or 'scripted bot'}: {result}")
    print(f"({time.perf_counter() - start:.0f} s)")


if __name__ == "__main__":
    main()
