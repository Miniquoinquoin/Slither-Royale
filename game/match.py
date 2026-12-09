import asyncio
import os
from dataclasses import fields

import numpy as np
from channels.layers import get_channel_layer

from core.config import Config
from core.game import Game
from core.state import GameState, wrap_angle
from rl.observation import action_to_turn, encode
from rl.policy import load_bot

TICK_SECONDS = float(os.getenv("TICK_SECONDS", "0.05"))

def serialize(state : GameState) -> dict:
    """Convert a GameState to a JSON-serializable dictionary."""
    return {f.name: getattr(state, f.name).tolist() if isinstance(getattr(state, f.name), np.ndarray) else getattr(state, f.name) for f in fields(state)}


class Match:
    group = "match"


    def __init__(self, usernames):
        self.config = Config()
        players = list(dict.fromkeys(usernames))[:self.config.n_snakes]
        self.slots = {player: i for i, player in enumerate(players)}
        self.target_angles = {}
        self.game = Game(self.config, seed=np.random.randint(0, 2**31 - 1))
        self.over = False
        # Free slots are driven by the trained policy (scripted bot as fallback).
        self.bot = load_bot(self.config.n_snakes)
        humans = set(self.slots.values())
        self.bot_slots = np.array(
            [i for i in range(self.config.n_snakes) if i not in humans], dtype=np.int64
        )

    def step(self):
        """Advance the game state by one tick."""
        actions = np.zeros(self.config.n_snakes, dtype=np.float32)
        if len(self.bot_slots):
            obs = encode(self.game.state, self.config)
            bot_actions = self.bot.act(obs)[self.bot_slots]
            actions[self.bot_slots] = action_to_turn(bot_actions, self.config)
        for slot, angle in self.target_angles.items():
            actions[slot] = wrap_angle(angle - self.game.state.angle[slot])
        return self.game.step(actions)


    async def run(self):
        """Run the game loop until the game is over."""
        layer = get_channel_layer()
        while not self.over:
            state = self.step()
            self.over = self.game.is_over()
            await layer.group_send(
                self.group,
                {
                    "type": "match.state",
                    "state":  {
                        **serialize(state),
                        "over": self.over,
                        "winner": self.winner(state),
                    },
                },
            )
            await asyncio.sleep(TICK_SECONDS)

    def winner(self, state):
        """Give the name of the winning player, or None if the game is not over."""
        if not self.over:
            return None
        alive = np.flatnonzero(state.alive)
        if len(alive) == 0:
            return None
        winner_slot = alive[0]
        names = {slot: name for name, slot in self.slots.items()}
        return names.get(winner_slot, f"Bot {winner_slot}")

current = None

def start(usernames):
    """Start a new match with the given usernames."""
    global current
    current = Match(usernames)
    current.task = asyncio.create_task(current.run())
    return current