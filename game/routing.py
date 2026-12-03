from django.urls import path

from game.consumers import GameConsumer, LobbyConsumer

websocket_urlpatterns = [
    path("ws/game/", GameConsumer.as_asgi()),
    path("ws/lobby/", LobbyConsumer.as_asgi()),
]