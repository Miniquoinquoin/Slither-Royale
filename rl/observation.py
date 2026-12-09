"""Observation encoding and action decoding, shared by training and the server.

NumPy only: the server imports this module, so it must not depend on Gymnasium,
PyTorch or Stable-Baselines3.

Every observation is egocentric: positions and angles are expressed in the frame
of the snake (x forward, y to the left), so the policy does not depend on where
the snake is on the map nor on its absolute heading.

Layout of one observation (``OBS_DIM`` floats):

- ``N_RAYS`` body rays: proximity of the nearest enemy body along each ray,
  ``1`` when touching, ``0`` when nothing within ``RAY_RANGE``.
- ``N_RAYS`` wall rays: proximity of the zone border along each ray.
- ``N_NEIGHBOURS`` x 6 features for the nearest enemy heads: egocentric
  position (x, y), relative heading (cos, sin), distance, presence flag.
- 6 global features: distance to the zone border, direction of the center
  (cos, sin), zone radius, zone shrinking flag, fraction of snakes alive.
"""

import numpy as np

from core.config import Config
from core.state import GameState, wrap_angle

N_ACTIONS = 3
"""Discrete actions: 0 = turn right, 1 = straight, 2 = turn left."""

N_RAYS = 16
RAY_RANGE = 24.0
N_NEIGHBOURS = 4
_NEIGHBOUR_FEATURES = 6
_GLOBAL_FEATURES = 6
_SEGMENT_STRIDE = 3

OBS_DIM = 2 * N_RAYS + N_NEIGHBOURS * _NEIGHBOUR_FEATURES + _GLOBAL_FEATURES

RAY_OFFSETS = wrap_angle(np.arange(N_RAYS) * 2 * np.pi / N_RAYS).astype(np.float32)
"""Ray angles relative to the heading: ray 0 is forward, ray k is k steps to the left."""

# Slices of the observation vector, useful for the scripted bot and the tests.
BODY_RAYS = slice(0, N_RAYS)
WALL_RAYS = slice(N_RAYS, 2 * N_RAYS)
NEIGHBOURS = slice(2 * N_RAYS, 2 * N_RAYS + N_NEIGHBOURS * _NEIGHBOUR_FEATURES)
GLOBALS = slice(OBS_DIM - _GLOBAL_FEATURES, OBS_DIM)


def action_to_turn(actions: np.ndarray, config: Config) -> np.ndarray:
    """Convert discrete actions to rotations understood by ``Game.step``.

    Args:
        actions (np.ndarray): Discrete actions in ``{0, 1, 2}``, shape [N].
        config (Config): Game parameters.

    Returns:
        np.ndarray: Rotation in radians of each snake, float32 of shape [N].
    """
    return ((np.asarray(actions) - 1) * config.max_turn_rate).astype(np.float32)


def _body_rays(state: GameState, config: Config, cos: np.ndarray, sin: np.ndarray) -> np.ndarray:
    """Distance to the nearest enemy body along each ray.

    A ray hits a segment when it passes closer than ``2 * radius`` to it, which is
    the engine's collision distance. Only one segment in ``_SEGMENT_STRIDE`` is
    tested, which shortens the distance by at most a fraction of a unit.

    Args:
        state (GameState): Current state.
        config (Config): Game parameters.
        cos (np.ndarray): Cosine of each ray's global angle, shape [N, R].
        sin (np.ndarray): Sine of each ray's global angle, shape [N, R].

    Returns:
        np.ndarray: Hit distance, ``RAY_RANGE`` when nothing is hit, shape [N, R].
    """
    # Segments are 0.5 apart and 4 wide (collision diameter): a subset is enough to
    # block every ray, and keeps the arrays small.
    body = state.body[:, ::_SEGMENT_STRIDE]
    n, length = body.shape[:2]
    segments = body.reshape(n * length, 2)
    owner = np.repeat(np.arange(n), length)

    reach = 2 * config.radius

    rel = segments[None, :, :] - state.heads[:, None, :]  # [N, M, 2]
    d2 = (rel**2).sum(axis=2)  # [N, M]
    # Only alive enemy segments that a ray could hit within RAY_RANGE are tested.
    near = (
        (d2 < (RAY_RANGE + reach) ** 2)
        & (owner[None, :] != np.arange(n)[:, None])
        & state.alive[owner][None, :]
    )
    head_idx, seg_idx = np.nonzero(near)  # sorted by head
    out = np.full(cos.shape, RAY_RANGE, dtype=np.float32)
    if len(head_idx) == 0:
        return out

    r = rel[head_idx, seg_idx]  # [K, 2]
    proj = cos[head_idx] * r[:, 0:1] + sin[head_idx] * r[:, 1:2]  # [K, R]
    perp2 = d2[head_idx, seg_idx][:, None] - proj * proj
    hit = (perp2 < reach**2) & (proj > -reach)
    dist = np.where(hit, proj - np.sqrt(np.maximum(reach**2 - perp2, 0.0)), RAY_RANGE)
    heads, starts = np.unique(head_idx, return_index=True)
    out[heads] = np.minimum.reduceat(dist, starts, axis=0)
    return np.clip(out, 0.0, RAY_RANGE)


def _wall_rays(state: GameState, cos: np.ndarray, sin: np.ndarray) -> np.ndarray:
    """Distance to the zone border along each ray.

    Solves ``|head + t * ray| = zone_radius`` for the positive root ``t``.

    Args:
        state (GameState): Current state.
        cos (np.ndarray): Cosine of each ray's global angle, shape [N, R].
        sin (np.ndarray): Sine of each ray's global angle, shape [N, R].

    Returns:
        np.ndarray: Distance to the border, capped to ``RAY_RANGE``, shape [N, R].
    """
    heads = state.heads
    b = heads[:, 0, None] * cos + heads[:, 1, None] * sin
    c = (heads**2).sum(axis=1)[:, None] - state.zone_radius**2
    t = -b + np.sqrt(np.clip(b**2 - c, 0.0, None))
    return np.clip(t, 0.0, RAY_RANGE)


def _neighbours(state: GameState, config: Config) -> np.ndarray:
    """Egocentric features of the nearest alive enemy heads.

    Args:
        state (GameState): Current state.
        config (Config): Game parameters.

    Returns:
        np.ndarray: Features, shape [N, N_NEIGHBOURS * 6].
    """
    n = config.n_snakes
    rel = state.heads[None, :, :] - state.heads[:, None, :]  # rel[i, j] = head j - head i
    dist = np.linalg.norm(rel, axis=2)
    enemy = state.alive[None, :] & ~np.eye(n, dtype=bool)
    dist_masked = np.where(enemy, dist, np.inf)

    k = min(N_NEIGHBOURS, n - 1)
    order = np.argsort(dist_masked, axis=1)[:, :k]  # [N, k]
    rows = np.arange(n)[:, None]

    cos_a, sin_a = np.cos(state.angle)[:, None], np.sin(state.angle)[:, None]
    r = rel[rows, order]  # [N, k, 2]
    x = (cos_a * r[..., 0] + sin_a * r[..., 1]) / RAY_RANGE
    y = (-sin_a * r[..., 0] + cos_a * r[..., 1]) / RAY_RANGE
    rel_angle = state.angle[order] - state.angle[:, None]
    d = dist[rows, order]
    present = np.isfinite(dist_masked[rows, order])

    feats = np.stack(
        [
            np.clip(x, -2, 2),
            np.clip(y, -2, 2),
            np.cos(rel_angle),
            np.sin(rel_angle),
            1.0 - np.clip(d / (2 * RAY_RANGE), 0.0, 1.0),
            np.ones_like(d),
        ],
        axis=2,
    )
    feats *= present[..., None]
    out = np.zeros((n, N_NEIGHBOURS, _NEIGHBOUR_FEATURES), dtype=np.float32)
    out[:, :k] = feats
    return out.reshape(n, -1)


def _globals(state: GameState, config: Config) -> np.ndarray:
    """Zone and game progress features.

    Args:
        state (GameState): Current state.
        config (Config): Game parameters.

    Returns:
        np.ndarray: Features, shape [N, 6].
    """
    n = config.n_snakes
    norm = np.linalg.norm(state.heads, axis=1)
    to_center = np.arctan2(-state.heads[:, 1], -state.heads[:, 0]) - state.angle
    near_center = norm < 1e-6
    return np.stack(
        [
            np.clip((state.zone_radius - norm) / config.map_radius, -1.0, 1.0),
            np.where(near_center, 0.0, np.cos(to_center)),
            np.where(near_center, 0.0, np.sin(to_center)),
            np.full(n, state.zone_radius / config.map_radius),
            np.full(n, float(state.tick >= config.zone_start_tick)),
            np.full(n, state.alive.sum() / n),
        ],
        axis=1,
    )


def encode(state: GameState, config: Config) -> np.ndarray:
    """Encode the observation of every snake at once.

    Args:
        state (GameState): Current state.
        config (Config): Game parameters.

    Returns:
        np.ndarray: Observations, float32 of shape [N, OBS_DIM]. Rows of dead
        snakes are zeros.
    """
    angles = state.angle[:, None] + RAY_OFFSETS[None, :]
    cos, sin = np.cos(angles), np.sin(angles)

    obs = np.empty((config.n_snakes, OBS_DIM), dtype=np.float32)
    obs[:, BODY_RAYS] = 1.0 - _body_rays(state, config, cos, sin) / RAY_RANGE
    obs[:, WALL_RAYS] = 1.0 - _wall_rays(state, cos, sin) / RAY_RANGE
    obs[:, NEIGHBOURS] = _neighbours(state, config)
    obs[:, GLOBALS] = _globals(state, config)
    obs[~state.alive] = 0.0
    return obs
