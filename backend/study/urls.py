from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import AvailabilityView, CheckInView, TaskViewSet

router = SimpleRouter(trailing_slash=False, use_regex_path=False)
router.register("tasks", TaskViewSet, basename="task")
urlpatterns = [
    path("availability/<str:date>", AvailabilityView.as_view()),
    path("check-ins/<str:date>", CheckInView.as_view()),
    *router.urls,
]
