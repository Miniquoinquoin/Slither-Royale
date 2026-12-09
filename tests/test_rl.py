import numpy as np
import pytest

from core import Config
from core.game import Game
from rl.bots import LEFT, RIGHT, STRAIGHT, ScriptedBot
from rl.observation import (
    BODY_RAYS,
    N_ACTIONS,
    N_RAYS,
    OBS_DIM,
    RAY_RANGE,
    WALL_RAYS,
    action_to_turn,
    encode,
)
from rl.policy import OPENING_TICKS, NumpyPolicy, OpeningBot, load_bot


def two_snakes(gap: float) -> Game:
    """Snake 0 at the origin facing +x, snake 1 lying across its path ``gap`` ahead."""
    config = Config(n_snakes=2, length=8)
    game = Game(config, seed=0)
    game.state.body[0] = np.stack([-np.arange(8) * 0.5, np.zeros(8)], axis=1)
    game.state.angle[0] = 0.0
    game.state.body[1] = np.stack([np.full(8, gap), np.arange(8) * 0.5 - 2.0], axis=1)
    game.state.angle[1] = np.pi / 2
    return game


def test_encode_shape_and_dead_rows():
    config = Config()
    game = Game(config, seed=0)
    game.state.alive[3] = False
    obs = encode(game.state, config)
    assert obs.shape == (config.n_snakes, OBS_DIM)
    assert obs.dtype == np.float32
    assert (obs[3] == 0).all()
    assert np.isfinite(obs).all()
    assert (np.abs(obs) <= 2).all()


def test_body_ray_sees_enemy_ahead():
    game = two_snakes(gap=10.0)
    obs = encode(game.state, game.config)
    expected = 1 - (10.0 - 2 * game.config.radius) / RAY_RANGE
    assert obs[0, BODY_RAYS][0] == pytest.approx(expected, abs=0.02)
    assert obs[0, BODY_RAYS][N_RAYS // 2] == 0  # nothing behind


def test_wall_ray_from_center():
    config = Config(n_snakes=2, length=8)
    game = Game(config, seed=0)
    game.state.body[0] = 0.0
    game.state.zone_radius = 12.0
    obs = encode(game.state, config)
    np.testing.assert_allclose(obs[0, WALL_RAYS], 1 - 12.0 / RAY_RANGE, atol=1e-5)


def test_encode_is_rotation_invariant():
    game = two_snakes(gap=10.0)
    before = encode(game.state, game.config)
    rot = np.pi / 3
    c, s = np.cos(rot), np.sin(rot)
    game.state.body[:] = game.state.body @ np.array([[c, s], [-s, c]], dtype=np.float32)
    game.state.angle[:] += rot
    after = encode(game.state, game.config)
    np.testing.assert_allclose(before[:, : 2 * N_RAYS], after[:, : 2 * N_RAYS], atol=1e-3)


def test_action_to_turn():
    config = Config()
    turns = action_to_turn(np.array([RIGHT, STRAIGHT, LEFT]), config)
    np.testing.assert_allclose(turns, [-config.max_turn_rate, 0, config.max_turn_rate])


def test_scripted_bot_turns_away_from_obstacle():
    game = two_snakes(gap=5.0)
    bot = ScriptedBot(2, np.random.default_rng(0))
    actions = bot.act(encode(game.state, game.config))
    assert actions[0] in (LEFT, RIGHT)


def test_scripted_bots_play_a_full_game():
    config = Config()
    game = Game(config, seed=1)
    bot = ScriptedBot(config.n_snakes, np.random.default_rng(1))
    while not game.is_over():
        actions = bot.act(encode(game.state, config))
        assert set(np.unique(actions)) <= {0, 1, 2}
        game.step(action_to_turn(actions, config))
    assert game.state.tick > 200


def random_policy(path, hidden=8, in_dim=OBS_DIM):
    rng = np.random.default_rng(0)
    np.savez(
        path,
        w0=rng.normal(size=(hidden, in_dim)),
        b0=np.zeros(hidden),
        w1=rng.normal(size=(N_ACTIONS, hidden)),
        b1=np.zeros(N_ACTIONS),
    )
    return path


def test_numpy_policy(tmp_path):
    policy = NumpyPolicy(random_policy(tmp_path / "p.npz"))
    obs = np.random.default_rng(1).uniform(-1, 1, (5, OBS_DIM)).astype(np.float32)
    actions = policy.act(obs)
    assert actions.shape == (5,)
    np.testing.assert_array_equal(actions, policy.logits(obs).argmax(axis=1))
    sampled = NumpyPolicy(tmp_path / "p.npz", deterministic=False).act(obs)
    assert ((sampled >= 0) & (sampled < N_ACTIONS)).all()


def test_numpy_policy_rejects_wrong_input_size(tmp_path):
    with pytest.raises(ValueError):
        NumpyPolicy(random_policy(tmp_path / "p.npz", in_dim=OBS_DIM + 1))


def test_load_bot_falls_back_to_scripted(tmp_path, monkeypatch):
    assert isinstance(load_bot(16, tmp_path / "missing.npz"), ScriptedBot)
    path = random_policy(tmp_path / "p.npz")
    assert isinstance(load_bot(16, path), OpeningBot)
    monkeypatch.setenv("BOT_MODE", "scripted")
    assert isinstance(load_bot(16, path), ScriptedBot)


def test_env_episode():
    pytest.importorskip("gymnasium")
    from rl.env import SlitherEnv

    env = SlitherEnv(Config())
    obs, _ = env.reset(seed=0)
    assert obs.shape == (OBS_DIM,)
    assert env.observation_space.contains(obs)
    done, steps = False, 0
    while not done:
        obs, _reward, terminated, truncated, info = env.step(STRAIGHT)
        done = terminated or truncated
        steps += 1
    assert set(info) == {"win", "kills", "rank", "ticks"}
    assert 1 <= info["rank"] <= 16
    assert info["ticks"] == steps


def test_match_drives_free_slots_with_bots():
    pytest.importorskip("channels")
    from game.match import Match

    match = Match(["alice"])
    assert 0 not in match.bot_slots
    assert len(match.bot_slots) == match.config.n_snakes - 1
    angles = match.game.state.angle.copy()
    match.step()
    assert match.game.state.tick == 1
    assert np.isfinite(match.game.state.angle).all()
    assert angles.shape == match.game.state.angle.shape


def test_opening_bot_switches_to_policy(tmp_path):
    policy = NumpyPolicy(random_policy(tmp_path / "p.npz"))
    bot = OpeningBot(policy, 16)
    game = Game(Config(), seed=0)
    obs = encode(game.state, game.config)
    for _ in range(OPENING_TICKS):
        bot.act(obs)
    np.testing.assert_array_equal(bot.act(obs), policy.act(obs))
