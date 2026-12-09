"""Export a Stable-Baselines3 PPO policy to NumPy weights.

The server runs the policy with ``rl.policy.NumpyPolicy``, without PyTorch::

    python -m rl.export rl/runs/<run>/final.zip rl/models/policy.npz
"""

import argparse
from pathlib import Path

import numpy as np
import torch
from stable_baselines3 import PPO


def policy_weights(model: PPO) -> dict[str, np.ndarray]:
    """Extract the actor's layers from a PPO model.

    Only the actor is kept: the critic (value network) is useless at inference.

    Args:
        model (PPO): Trained model with an ``MlpPolicy`` and tanh activations.

    Returns:
        dict[str, np.ndarray]: ``w0, b0, ...`` hidden layers then action head.
    """
    layers = [m for m in model.policy.mlp_extractor.policy_net if isinstance(m, torch.nn.Linear)]
    layers.append(model.policy.action_net)
    weights = {}
    for i, layer in enumerate(layers):
        weights[f"w{i}"] = layer.weight.detach().cpu().numpy().astype(np.float32)
        weights[f"b{i}"] = layer.bias.detach().cpu().numpy().astype(np.float32)
    return weights


def export(model: PPO, path: str | Path) -> Path:
    """Write the actor's weights to an ``.npz`` file.

    Args:
        model (PPO): Trained model.
        path (str | Path): Output file.

    Returns:
        Path: The written file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        np.savez(f, **policy_weights(model))
    tmp.replace(path)  # atomic: self-play envs never read a half-written file
    return path


def main() -> None:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", type=Path, help="SB3 .zip checkpoint")
    parser.add_argument("output", type=Path, help="output .npz")
    args = parser.parse_args()
    print(export(PPO.load(args.model, device="cpu"), args.output))


if __name__ == "__main__":
    main()
