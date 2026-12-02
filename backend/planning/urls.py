from django.urls import path

from . import api

urlpatterns = [
    path("plans/<str:date>", api.PlanView.as_view()),
    path("plans/<str:date>/drafts", api.ManualDraftView.as_view()),
    path("proposals/<uuid:proposal_id>", api.ProposalView.as_view()),
    path("proposals/<uuid:proposal_id>/confirm", api.ConfirmView.as_view()),
    path("proposals/<uuid:proposal_id>/reject", api.RejectView.as_view()),
    path("deadline-risks", api.RiskView.as_view()),
]
