from django.contrib import admin
from django.urls import include, path


def crash(request):
    raise RuntimeError("Crash test 500")

urlpatterns = [
    path("", include("game.urls")),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("crash-500-test/", crash),
]

