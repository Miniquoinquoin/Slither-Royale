from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from server import views


def crash(request):
    raise RuntimeError("Crash test 500")

urlpatterns = [
    path("game/", include("game.urls")),
    path("home/", views.home, name="home"),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("crash-500-test/", crash),
    path("", RedirectView.as_view(url="/home/")),
]

