from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from study.api import WindowSerializer, selected_date

from . import services
from .models import PlanProposal
from .risks import evaluate_risks
from .validator import Snapshot


class DraftBlock(WindowSerializer):
    id = serializers.UUIDField(format="hex_verbose", required=False)
    task_id = serializers.UUIDField(
        format="hex_verbose", allow_null=True, required=False
    )
    locked = serializers.BooleanField(required=False)


class DraftInput(serializers.Serializer):
    base_revision = serializers.IntegerField(min_value=0)
    blocks = DraftBlock(many=True, max_length=100)
    late_task_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list, max_length=100
    )
    unlock_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list, max_length=100
    )

    def as_payload(self):
        data = self.validated_data
        return {
            **data,
            "blocks": [
                {
                    key: str(value)
                    if key in {"id", "task_id"} and value is not None
                    else value
                    for key, value in block.items()
                }
                for block in data["blocks"]
            ],
            "late_task_ids": [str(item) for item in data["late_task_ids"]],
            "unlock_ids": [str(item) for item in data["unlock_ids"]],
        }


class ConfirmInput(serializers.Serializer):
    candidate_id = serializers.UUIDField()
    accept_changes = serializers.BooleanField(default=False, required=False)
    late_task_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list, max_length=100
    )


class RiskSerializer(serializers.Serializer):
    task_id = serializers.UUIDField()
    deadline = serializers.DateTimeField()
    status = serializers.ChoiceField(
        choices=[
            "overdue",
            "at_risk",
            "insufficient_information",
            "no_known_time_conflict",
        ]
    )
    reported_missed = serializers.BooleanField()
    shortfall_minutes = serializers.IntegerField(allow_null=True)
    affected_task_ids = serializers.ListField(child=serializers.UUIDField())


class BlockOutput(WindowSerializer):
    id = serializers.UUIDField()
    task_id = serializers.UUIDField(allow_null=True)
    title = serializers.CharField(allow_blank=True)
    load = serializers.CharField(allow_null=True)
    kind = serializers.ChoiceField(choices=["study", "rest"])
    planned_minutes = serializers.IntegerField()
    locked = serializers.BooleanField()
    fixed = serializers.BooleanField()


class DeferredSerializer(serializers.Serializer):
    task_id = serializers.UUIDField()
    remaining_minutes = serializers.IntegerField(allow_null=True)
    reason = serializers.CharField()


class PlanDetails(serializers.Serializer):
    blocks = BlockOutput(many=True)
    study_minutes = serializers.IntegerField(required=False)
    high_focus_minutes = serializers.IntegerField(required=False)
    unallocated = DeferredSerializer(many=True, required=False)
    risks = RiskSerializer(many=True, required=False)
    diff = serializers.DictField(
        required=False, child=serializers.ListField(child=serializers.UUIDField())
    )
    strategy = serializers.CharField(required=False)
    explanation = serializers.CharField(required=False)


class PlanOutput(PlanDetails):
    replan_needed = serializers.BooleanField(required=False)
    id = serializers.UUIDField(allow_null=True)
    date = serializers.DateField()
    timezone = serializers.CharField()
    base_revision = serializers.IntegerField()
    revision = serializers.IntegerField(allow_null=True)


class CandidateOutput(PlanDetails):
    id = serializers.UUIDField()
    estimate_suggestion = serializers.DictField(required=False)
    schedule = serializers.BooleanField(required=False)


class ProposedChangeOutput(serializers.Serializer):
    kind = serializers.ChoiceField(
        choices=[
            "create_task",
            "create_daily_series",
            "update_task",
            "archive_task",
            "delete_task",
            "check_in",
            "availability",
        ]
    )
    id = serializers.UUIDField(allow_null=True)
    payload = serializers.DictField(
        help_text=(
            "Action fields. A daily series takes title, start_date, optional ISO weekdays "
            "(1-7; omitted means daily), estimate_minutes or duration_minutes, and optional local time (HH:MM)."
        )
    )


class ProposalOutput(serializers.Serializer):
    id = serializers.UUIDField()
    date = serializers.DateField()
    timezone = serializers.CharField()
    base_revision = serializers.IntegerField()
    status = serializers.CharField()
    expires_at = serializers.DateTimeField()
    candidates = CandidateOutput(many=True)
    proposed_changes = ProposedChangeOutput(many=True)


IDEMPOTENCY_HEADER = OpenApiParameter(
    "Idempotency-Key", str, OpenApiParameter.HEADER, required=True
)


class PlanView(APIView):
    @extend_schema(responses=PlanOutput)
    def get(self, request, date):
        return Response(
            services.current_plan(Snapshot(request.user, selected_date(date)))
        )


class ManualDraftView(APIView):
    @extend_schema(
        request=DraftInput,
        responses={201: ProposalOutput},
        parameters=[IDEMPOTENCY_HEADER],
    )
    def post(self, request, date):
        day = selected_date(date, request.user)
        data = DraftInput(data=request.data)
        data.is_valid(raise_exception=True)
        result = services.create_draft(
            request.user.pk,
            day,
            data.as_payload(),
            request.headers.get("Idempotency-Key"),
        )
        return Response(result, status=201)


class ProposalView(APIView):
    @extend_schema(responses=ProposalOutput)
    def get(self, request, proposal_id):
        proposal = get_object_or_404(PlanProposal, owner=request.user, pk=proposal_id)
        return Response(services.proposal_payload(proposal))

    @extend_schema(request=DraftInput, responses=ProposalOutput)
    def patch(self, request, proposal_id):
        data = DraftInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            services.edit_draft(request.user.pk, proposal_id, data.as_payload())
        )


class ConfirmView(APIView):
    @extend_schema(
        request=ConfirmInput, responses=PlanOutput, parameters=[IDEMPOTENCY_HEADER]
    )
    def post(self, request, proposal_id):
        data = ConfirmInput(data=request.data)
        data.is_valid(raise_exception=True)
        payload = {
            "candidate_id": str(data.validated_data["candidate_id"]),
            "accept_changes": data.validated_data["accept_changes"],
            "late_task_ids": [
                str(item) for item in data.validated_data["late_task_ids"]
            ],
        }
        return Response(
            services.confirm(
                request.user.pk,
                proposal_id,
                payload,
                request.headers.get("Idempotency-Key"),
            )
        )


class RejectView(APIView):
    @extend_schema(request=None, responses=ProposalOutput)
    def post(self, request, proposal_id):
        return Response(services.reject(request.user.pk, proposal_id))


class RiskView(APIView):
    @extend_schema(responses=RiskSerializer(many=True))
    def get(self, request):
        return Response(evaluate_risks(request.user, timezone.now()))
