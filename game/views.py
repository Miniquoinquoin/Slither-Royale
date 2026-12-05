from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def lobby(request):
    return render(request, "lobby.html")

@login_required
def gamePage(request):
    return render(request, "game.html")