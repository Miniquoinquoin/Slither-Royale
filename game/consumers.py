import asyncio
import math
import os
from dataclasses import fields

import numpy as np
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.template.loader import render_to_string

from core.config import Config
from core.game import Game
from core.state import GameState, wrap_angle

TICK_SECONDS = float(os.getenv("TICK_SECONDS", 0.05))
PLAYER = 0

def serialize(state : GameState) -> dict:
    """Convert a GameState to a JSON-serializable dictionary."""
    return {f.name: getattr(state, f.name).tolist() if isinstance(getattr(state, f.name), np.ndarray) else getattr(state, f.name) for f in fields(state)}

class GameConsumer(AsyncJsonWebsocketConsumer):
    task = None
    target_angle = None

    async def connect(self):
        """Handle a new WebSocket connection."""
        if not self.scope["user"].is_authenticated:
            await self.close()
            return
        await self.accept()
        self.task = asyncio.create_task(self.game_loop())

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection.
        
        Args:
            close_code (int): The WebSocket close code. (Unused but required by the interface)
        """
        if self.task:
            self.task.cancel()

    async def receive_json(self, content):
        """Handle incoming JSON messages from the client.
        
        Args:
            content (dict): The JSON message received from the client.
        """
        angle = content.get("angle")
        if angle is not None and math.isfinite(angle):
            self.target_angle = angle

    async def game_loop(self):
        """Main game loop that updates the game state and sends it to the client."""
        config = Config()
        game = Game(config, seed=np.random.randint(0, 2**32 - 1))
        while True:
            actions = np.zeros(config.n_snakes, dtype=np.float32)
            if self.target_angle is not None:
                actions[PLAYER] = wrap_angle(self.target_angle - game.state.angle[PLAYER])
            state = game.step(actions)
            await self.send_json(serialize(state))
            if not state.alive[PLAYER]:
                game = Game(config, seed=np.random.randint(0, 2**32 - 1))
            await asyncio.sleep(TICK_SECONDS)


class LobbyConsumer(AsyncJsonWebsocketConsumer):
    group = "lobby"
    players = []
    usernames = None

    async def connect(self):
        """Handle a new WebSocket connection to the lobby."""
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close()
            return
        self.usernames = user.get_username()
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        self.players.append(self.usernames)
        await self.broadcast()


    async def disconnect(self, close_code):
        if self.usernames is None:
            return
        await self.channel_layer.group_discard(self.group, self.channel_name)
        self.players.remove(self.usernames)
        await self.broadcast()

    async def broadcast(self):
        """Broadcast the current list of players to all clients in the lobby."""
        await self.channel_layer.group_send(
            self.group,
            {
                "type": "lobby.update",
                "players": self.players,
            },
        )

    async def lobby_update(self, event):
        """Send the updated list of players to the client."""
        await self.send(text_data=render_to_string("players.html", event))