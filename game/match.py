import os
from channels.layers import get_channel_layer
import asyncio
import numpy as np
from dataclasses import fields

from core.config import Config
from core.game import Game
from core.state import GameState, wrap_angle


TICK_SECONDS = float(os.getenv("TICK_SECONDS", 0.05))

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
        self.game = Game(self.config, seed=np.random.randint(0, 2**32 - 1))
        self.over = False

    def step(self):
        """Advance the game state by one tick."""
        actions = np.zeros(self.config.n_snakes, dtype=np.float32)
        for slot, angle in self.target_angles.items():
            actions[slot] = wrap_angle(angle - self.game.state.angle[slot])
        return self.game.step(actions)


    async def run(self):
        """Run the game loop until the game is over."""
        layer = get_channel_layer()
        await asyncio.sleep(3)
        while not self.over:
            state = self.step()
            await layer.group_send(
                self.group,
                {
                    "type": "match.state",
                    "state": serialize(state),
                },
            )
            if self.game.is_over():
                self.over = True
            await asyncio.sleep(TICK_SECONDS)



current = None

def start(usernames):
    """Start a new match with the given usernames."""
    global current
    current = Match(usernames)
    current.task = asyncio.create_task(current.run())
    return current