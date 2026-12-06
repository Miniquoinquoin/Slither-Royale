import math
from typing import ClassVar

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.template.loader import render_to_string

import game.match as matches


class GameConsumer(AsyncJsonWebsocketConsumer):
    match = None
    slot = None

    async def connect(self):
        """Handle a new WebSocket connection to the game."""
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close()
            return
        current = matches.current
        if current is None or current.over:
            await self.close()
            return
        self.match = current
        self.slot = self.match.slots.get(user.get_username())
        await self.channel_layer.group_add(self.match.group, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        """Handle the WebSocket disconnection.
        
        Args:
            close_code (int): The WebSocket close code, given by the WebSocket protocol.
        """
        if self.match:
            await self.channel_layer.group_discard(self.match.group, self.channel_name)

    async def receive_json(self, content):
        """Handle incoming JSON messages from the WebSocket.
        
        Args:
            content (dict): The JSON message received from the WebSocket.
        """
        angle = content.get("angle")
        if self.slot is None or not isinstance(angle, (int, float)):
            return
        if math.isfinite(angle):
            self.match.target_angles[self.slot] = angle

    async def match_state(self, event):
        """Send the current game state to the client.
        
        Args:
            event (dict): The event containing the game state.
        """
        await self.send_json({**event["state"], "slot": self.slot})


class LobbyConsumer(AsyncJsonWebsocketConsumer):
    group = "lobby"
    players: ClassVar[set[str]] = set()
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
        self.players.add(self.usernames)
        await self.broadcast()


    async def disconnect(self, close_code):
        if self.usernames is None:
            return
        await self.channel_layer.group_discard(self.group, self.channel_name)
        self.players.discard(self.usernames)
        await self.broadcast()

    async def broadcast(self):
        """Broadcast the current list of players to all clients in the lobby."""
        await self.channel_layer.group_send(
            self.group,
            {
                "type": "lobby.update",
                "players": sorted(self.players),
            },
        )

    async def lobby_update(self, event):
        """Send the updated list of players to the client."""
        await self.send(text_data=render_to_string("players.html", event))

    async def receive_json(self, content):
        """Handle incoming JSON messages from the WebSocket."""
        if content.get("action") != "start":
            return
        if matches.current and not matches.current.over:
            return
        matches.start(sorted(self.players))
        await self.channel_layer.group_send(
            self.group,
            {
                "type": "lobby.start",
            },
        )

    async def lobby_start(self, event):
        """Notify the client that the game has started."""
        await self.send(text_data="start")