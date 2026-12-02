from django.urls import path

from .api import ConversationView, GenerateView, MessageView
from .briefing import BriefingView, ClearLearningView
from .transcription import TranscribeView

urlpatterns = [
    path("plans/generate", GenerateView.as_view()),
    path("plans/replan", GenerateView.as_view(replan=True)),
    path("assistant/transcribe", TranscribeView.as_view()),
    path("assistant/messages", MessageView.as_view()),
    path("assistant/conversations/<uuid:conversation_id>", ConversationView.as_view()),
    path("briefing/<str:date>", BriefingView.as_view()),
    path("history/clear", ClearLearningView.as_view()),
]
