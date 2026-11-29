from django.urls import path

from game import views

urlpatterns = [
    path("", views.lobby, name="lobby"),
    path("game/", views.gamePage, name="game")
]