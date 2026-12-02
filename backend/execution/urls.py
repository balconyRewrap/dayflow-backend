from django.urls import path

from . import api

urlpatterns = [
    path("sessions/start", api.NewSessionView.as_view()),
    path("sessions/current", api.CurrentSessionView.as_view()),
    path("sessions/self-reports", api.SelfReportView.as_view()),
    path("sessions/<uuid:session_id>", api.SessionDetailView.as_view()),
    path(
        "sessions/<uuid:session_id>/pause",
        api.SessionTransitionView.as_view(action="pause"),
    ),
    path(
        "sessions/<uuid:session_id>/resume",
        api.SessionTransitionView.as_view(action="resume"),
    ),
    path("sessions/<uuid:session_id>/finish", api.FinishSessionView.as_view()),
    path("sessions/<uuid:session_id>/cancel", api.CancelSessionView.as_view()),
    path("progress-check-ins", api.ProgressView.as_view()),
    path("reminders/<str:date>", api.ReminderView.as_view()),
]
