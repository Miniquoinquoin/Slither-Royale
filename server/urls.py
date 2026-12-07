from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from django.db import connection
from django.http import HttpResponse

from server import views


def crash(request):
    """Liveness requeste to simulate an 500 error

    Args:
        request : The incoming HTTP request.

    Raises:
        RuntimeError: Simulates a 500 error for testing purposes.
    """
    raise RuntimeError("Crash test 500")

def health(request):
    """Liveness probe for Docker health checks.

    Args:
        request: The incoming HTTP request.

    Returns:
        A plain-text ``ok`` response.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")

urlpatterns = [
    path("game/", include("game.urls")),
    path("home/", views.home, name="home"),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("crash-500-test/", crash),
    path("health/", health),
    path("", RedirectView.as_view(url="/home/")),
]

