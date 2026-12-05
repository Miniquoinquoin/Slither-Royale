from django.urls import path
from django.views.generic import RedirectView

from game import views

urlpatterns = [
    path("lobby/", views.lobby, name="lobby"),
    path("game/", views.gamePage, name="game"),

    path("", RedirectView.as_view(url="lobby/")),
]