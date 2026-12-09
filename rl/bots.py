"""Scripted bots: avoid obstacles and stay inside the zone.

They are the baseline the RL policy is trained against and evaluated against, and
the fallback used by the server when no trained policy is available.
"""

import numpy as np

from rl.observation import BODY_RAYS, GLOBALS, N_RAYS, NEIGHBOURS, RAY_RANGE, WALL_RAYS

LEFT, STRAIGHT, RIGHT = 2, 1, 0

# Distance (map units) under which an obstacle ahead triggers an avoidance turn.
_DANGER_DISTANCE = 9.0
# An enemy head closer than this (map units) and in front of the bot makes it veer away.
_HEAD_DISTANCE = 12.0
# Distance to the zone border (fraction of map radius) under which bots go back inward.
_EDGE_MARGIN = 0.12
# Probability per tick of picking a new wandering direction.
_WANDER_CHANGE = 0.04


class ScriptedBot:
    """Rule-based controller for any number of snakes.

    Args:
        n_snakes (int): Number of snakes controlled.
        rng (np.random.Generator | None): Random generator for wandering.
            Defaults to a fresh unseeded generator.
    """

    def __init__(self, n_snakes: int, rng: np.random.Generator | None = None) -> None:
        self.rng = rng if rng is not None else np.random.default_rng()
        # Each bot dodges always to the same side: flipping sides when heads are
        # symmetric makes bots zigzag straight into each other.
        self.handed = self.rng.choice([LEFT, RIGHT], size=n_snakes)
        # Snakes spawn facing the center: start by peeling off to the side.
        self.wander = self.handed.copy()

    def act(self, obs: np.ndarray) -> np.ndarray:
        """Choose an action for every snake.

        Args:
            obs (np.ndarray): Observations from ``rl.observation.encode``, shape [N, D].

        Returns:
            np.ndarray: Discrete actions in ``{0, 1, 2}``, int64 of shape [N].
        """
        free = 1.0 - np.maximum(obs[:, BODY_RAYS], obs[:, WALL_RAYS])  # [N, R], 1 = clear
        ray = np.arange(N_RAYS)
        left_side = free[:, (ray >= 1) & (ray <= 4)].sum(axis=1)
        right_side = free[:, (ray >= N_RAYS - 4)].sum(axis=1)
        ahead = free[:, [N_RAYS - 1, 0, 1]].min(axis=1) * RAY_RANGE

        edge_dist, center_cos, center_sin = obs[:, GLOBALS][:, :3].T

        change = self.rng.random(len(obs)) < _WANDER_CHANGE
        new_wander = self.rng.choice([RIGHT, STRAIGHT, STRAIGHT, LEFT], size=len(obs))
        self.wander = np.where(change, new_wander, self.wander)

        actions = self.wander.copy()
        # Nearest enemy head, egocentric (x forward, y left), in map units.
        nearest = obs[:, NEIGHBOURS][:, :2] * RAY_RANGE
        present = obs[:, NEIGHBOURS][:, 5] > 0
        head_close = present & (nearest[:, 0] > 0) & (np.hypot(*nearest.T) < _HEAD_DISTANCE)
        actions[head_close] = self.handed[head_close]
        near_edge = (edge_dist < _EDGE_MARGIN) & (center_cos < 0.9)
        actions[near_edge] = np.where(center_sin[near_edge] > 0, LEFT, RIGHT)
        danger = ahead < _DANGER_DISTANCE
        actions[danger] = np.where(left_side[danger] >= right_side[danger], LEFT, RIGHT)
        return actions.astype(np.int64)
