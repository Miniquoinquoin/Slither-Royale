from channels.generic.websocket import AsyncJsonWebsocketConsumer

class GameConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        """Handle a new WebSocket connection."""
        if not self.scope["user"].is_authenticated:
            await self.close()
            return
        await self.accept()
        await self.send_json({"connected": self.scope["user"].username})

    async def receive_json(self, content):
        """Handle incoming JSON messages from the client."""
        await self.send_json({"message": "Message received", "content": content})


