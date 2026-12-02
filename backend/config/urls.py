from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.http import require_safe
from drf_spectacular.views import SpectacularAPIView


@require_safe
def liveness(request):
    return JsonResponse({"status": "ok"})


@require_safe
def readiness(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})


urlpatterns = [
    path("healthz", liveness),
    path("readyz", readiness),
    path("api/v1/schema", SpectacularAPIView.as_view()),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("study.urls")),
    path("api/v1/", include("assistant.urls")),
    path("api/v1/", include("planning.urls")),
    path("api/v1/", include("execution.urls")),
]
