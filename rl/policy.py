"""NumPy inference of the trained policy.

The server runs the policy with NumPy only: the weights exported by
``rl.export`` are a handful of matrices, PyTorch is not needed to multiply them.
"""

import os
from pathlib import Path

import numpy as np

from rl.bots import ScriptedBot
from rl.observation import OBS_DIM

DEFAULT_POLICY = Path(__file__).resolve().parent / "models" / "policy.npz"
OPENING_TICKS = 15
"""Ticks during which game bots peel off like scripted bots before the policy plays."""


class NumpyPolicy:
    """Multi-layer perceptron with tanh activations, as built by Stable-Baselines3.

    The ``.npz`` file holds ``w0, b0, w1, b1, ...``: hidden layers then the
    action head. Weights are stored as ``[out, in]``, like ``torch.nn.Linear``.

    Args:
        path (str | Path): Path to the ``.npz`` file written by ``rl.export``.
        deterministic (bool, optional): Take the most likely action instead of
            sampling. Defaults to True.
        rng (np.random.Generator | None, optional): Generator used to sample.

    Raises:
        ValueError: If the weights do not match ``OBS_DIM``.
    """

    def __init__(
        self,
        path: str | Path,
        deterministic: bool = True,
        rng: np.random.Generator | None = None,
    ) -> None:
        data = np.load(path)
        n_layers = len([k for k in data.files if k.startswith("w")])
        self.weights = [data[f"w{i}"].astype(np.float32) for i in range(n_layers)]
        self.biases = [data[f"b{i}"].astype(np.float32) for i in range(n_layers)]
        if self.weights[0].shape[1] != OBS_DIM:
            raise ValueError(
                f"policy expects {self.weights[0].shape[1]} inputs, observations have {OBS_DIM}"
            )
        self.deterministic = deterministic
        self.rng = rng if rng is not None else np.random.default_rng()

    def logits(self, obs: np.ndarray) -> np.ndarray:
        """Forward pass.

        Args:
            obs (np.ndarray): Observations, shape [N, OBS_DIM].

        Returns:
            np.ndarray: Action logits, shape [N, N_ACTIONS].
        """
        x = obs.astype(np.float32)
        for w, b in zip(self.weights[:-1], self.biases[:-1], strict=True):
            x = np.tanh(x @ w.T + b)
        return x @ self.weights[-1].T + self.biases[-1]

    def act(self, obs: np.ndarray) -> np.ndarray:
        """Choose an action for every snake.

        Args:
            obs (np.ndarray): Observations, shape [N, OBS_DIM].

        Returns:
            np.ndarray: Discrete actions, int64 of shape [N].
        """
        logits = self.logits(obs)
        if self.deterministic:
            return logits.argmax(axis=1).astype(np.int64)
        p = np.exp(logits - logits.max(axis=1, keepdims=True))
        p /= p.sum(axis=1, keepdims=True)
        u = self.rng.random((len(p), 1))
        return (p.cumsum(axis=1) < u).sum(axis=1).clip(0, p.shape[1] - 1).astype(np.int64)


class OpeningBot:
    """Scripted opening, then the trained policy.

    Snakes spawn facing the center. A deterministic policy shared by every bot
    makes them all react the same way, and some games end in a pile-up at the
    center after a few seconds. Scripted bots peel off to a random side first,
    which breaks the symmetry.

    Args:
        policy (NumpyPolicy): Trained policy.
        n_snakes (int): Number of snakes in the game.
        opening_ticks (int, optional): Ticks played by the scripted bot.
            Defaults to ``OPENING_TICKS``.
    """

    def __init__(
        self, policy: NumpyPolicy, n_snakes: int, opening_ticks: int = OPENING_TICKS
    ) -> None:
        self.policy = policy
        self.scripted = ScriptedBot(n_snakes)
        self.opening_ticks = opening_ticks
        self.ticks = 0

    def act(self, obs: np.ndarray) -> np.ndarray:
        """Choose an action for every snake; call it exactly once per tick.

        Args:
            obs (np.ndarray): Observations of every snake, shape [N, OBS_DIM].

        Returns:
            np.ndarray: Discrete actions, int64 of shape [N].
        """
        self.ticks += 1
        if self.ticks <= self.opening_ticks:
            return self.scripted.act(obs)
        return self.policy.act(obs)


def load_bot(n_snakes: int, path: str | Path | None = None) -> OpeningBot | ScriptedBot:
    """Load the bot used to fill the free slots of a game.

    The ``BOT_MODE`` environment variable forces ``scripted``; ``BOT_POLICY``
    overrides the weights path.

    Args:
        n_snakes (int): Number of snakes in the game.
        path (str | Path | None, optional): Weights to load. Defaults to
            ``BOT_POLICY`` or ``rl/models/policy.npz``.

    Returns:
        OpeningBot | ScriptedBot: The trained policy (after a scripted opening) if
        its weights exist, otherwise the scripted bot.
    """
    if os.getenv("BOT_MODE", "rl") == "scripted":
        return ScriptedBot(n_snakes)
    path = Path(path or os.getenv("BOT_POLICY", DEFAULT_POLICY))
    if not path.is_file():
        return ScriptedBot(n_snakes)
    return OpeningBot(NumpyPolicy(path), n_snakes)
