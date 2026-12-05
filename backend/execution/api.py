from datetime import UTC

from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_view
from planning.api import IDEMPOTENCY_HEADER
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from study.api import CheckInSerializer, selected_date
from study.models import DailyCheckIn, StudyTask
from study.time_windows import parse_instant

from . import progress, reminders, services
from .models import OPEN_STATUSES, ProgressCheckIn, StudySession


class EventTimestamp(serializers.DateTimeField):
    def to_internal_value(self, value):
        try:
            return parse_instant(value).astimezone(UTC)
        except ValueError as error:
            raise serializers.ValidationError(str(error)) from error


class TargetInput(serializers.Serializer):
    task_id = serializers.UUIDField(required=False)
    plan_id = serializers.UUIDField(required=False)
    block_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if ("plan_id" in attrs) != ("block_id" in attrs):
            raise serializers.ValidationError("Supply both plan_id and block_id.")
        return attrs


class StudyTargetInput(TargetInput):
    reported_load = serializers.ChoiceField(
        choices=StudyTask.Load.choices, required=False
    )
    energy = serializers.ChoiceField(
        choices=DailyCheckIn.Energy.choices, required=False
    )
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "task_id" not in attrs and "block_id" not in attrs:
            raise serializers.ValidationError("Provide a task or a study block.")
        return attrs


class StartInput(StudyTargetInput):
    occurred_at = EventTimestamp(
        required=False,
        help_text="Optional offset timestamp. Accepts up to five minutes before server time or 30 seconds ahead. Small future skew is clamped to server time.",
    )


class OutcomeInput(serializers.Serializer):
    outcome = serializers.ChoiceField(
        choices=["session_finished", "task_completed", "incomplete"]
    )
    remaining_minutes = serializers.IntegerField(
        min_value=0, max_value=14400, allow_null=True, required=False
    )
    preserve_remaining = serializers.BooleanField(
        required=False,
        help_text=(
            "When true, snapshot the task's current remaining minutes at commit. "
            "Use for an open task and omit remaining_minutes."
        ),
    )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        preserve = attrs.get("preserve_remaining")
        if not preserve:
            # Keep the original idempotency payload for callers that omit the option.
            attrs.pop("preserve_remaining", None)
        if preserve and (
            "remaining_minutes" in attrs or attrs["outcome"] == "task_completed"
        ):
            raise serializers.ValidationError(
                {
                    "preserve_remaining": (
                        "Use only for an open task without an explicit remaining estimate."
                    )
                }
            )
        if attrs["outcome"] == "task_completed" and attrs.get(
            "remaining_minutes"
        ) not in (0, None):
            raise serializers.ValidationError(
                {"remaining_minutes": "A completed task has zero remaining minutes."}
            )
        return attrs


class SelfReportInput(OutcomeInput, StudyTargetInput):
    active_minutes = serializers.IntegerField(min_value=1, max_value=1440)
    work_date = serializers.DateField(
        required=False,
        help_text="Local date when the work occurred. Defaults to the block date or today.",
    )


class TransitionInput(serializers.Serializer):
    session_revision = serializers.IntegerField(min_value=1)
    occurred_at = EventTimestamp(
        required=False,
        help_text="Optional offset timestamp within five minutes before server time or 30 seconds ahead. Admission also requires chronological session events.",
    )


class CancelInput(TransitionInput):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class FinishInput(OutcomeInput, CancelInput):
    reported_load = serializers.ChoiceField(
        choices=StudyTask.Load.choices, required=False
    )
    energy = serializers.ChoiceField(
        choices=DailyCheckIn.Energy.choices, required=False
    )


class PauseOutput(serializers.Serializer):
    started_at = serializers.DateTimeField()
    ended_at = serializers.DateTimeField(allow_null=True)


class SessionOutput(serializers.Serializer):
    id = serializers.UUIDField()
    task_id = serializers.UUIDField()
    plan_id = serializers.UUIDField(allow_null=True)
    block_id = serializers.UUIDField(allow_null=True)
    status = serializers.ChoiceField(choices=StudySession.Status)
    source = serializers.ChoiceField(choices=StudySession.Source)
    session_revision = serializers.IntegerField()
    base_revision = serializers.IntegerField()
    server_time = serializers.DateTimeField()
    started_at = serializers.DateTimeField(allow_null=True)
    ended_at = serializers.DateTimeField(allow_null=True)
    work_date = serializers.DateField()
    timezone = serializers.CharField()
    active_minutes = serializers.IntegerField(
        help_text="Active elapsed time floored to whole minutes, or user-reported minutes for a self report. Includes accrued time for an open session."
    )
    completed_task = serializers.BooleanField()
    remaining_minutes = serializers.IntegerField(allow_null=True)
    original_estimate_minutes = serializers.IntegerField()
    estimate_minutes = serializers.IntegerField()
    planned_start = serializers.DateTimeField(allow_null=True)
    planned_end = serializers.DateTimeField(allow_null=True)
    planned_minutes = serializers.IntegerField(allow_null=True)
    started_late = serializers.BooleanField(allow_null=True)
    ended_late = serializers.BooleanField(allow_null=True)
    ended_early = serializers.BooleanField(allow_null=True)
    activity_type = serializers.CharField()
    subject = serializers.CharField(allow_blank=True)
    load = serializers.ChoiceField(choices=StudyTask.Load.choices)
    reported_load = serializers.ChoiceField(
        choices=StudyTask.Load.choices, allow_null=True
    )
    energy = serializers.ChoiceField(
        choices=DailyCheckIn.Energy.choices, allow_null=True
    )
    reason = serializers.CharField(allow_blank=True)
    pauses = PauseOutput(many=True)


class CurrentSessionOutput(serializers.Serializer):
    session = SessionOutput(allow_null=True)


class SessionDetailView(APIView):
    @extend_schema(responses=SessionOutput)
    def get(self, request, session_id):
        session = services.owned_session(request.user, session_id)
        return Response(services.session_payload(session, request.user, timezone.now()))


class CurrentSessionView(APIView):
    @extend_schema(responses=CurrentSessionOutput)
    def get(self, request):
        session = (
            StudySession.objects.filter(owner=request.user, status__in=OPEN_STATUSES)
            .select_related("block")
            .first()
        )
        return Response(
            {
                "session": services.session_payload(
                    session, request.user, timezone.now()
                )
                if session
                else None
            }
        )


class NewSessionView(APIView):
    input_serializer = StartInput
    retrospective = False

    @extend_schema(
        request=StartInput,
        responses={201: SessionOutput},
        parameters=[IDEMPOTENCY_HEADER],
    )
    def post(self, request):
        data = self.input_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            services.create_session(
                request.user.pk,
                data.validated_data,
                request.headers.get("Idempotency-Key"),
                retrospective=self.retrospective,
            ),
            status=201,
        )


@extend_schema_view(
    post=extend_schema(
        request=SelfReportInput,
        responses={201: SessionOutput},
        parameters=[IDEMPOTENCY_HEADER],
    )
)
class SelfReportView(NewSessionView):
    input_serializer = SelfReportInput
    retrospective = True


class SessionTransitionView(APIView):
    input_serializer = TransitionInput
    action = ""

    @extend_schema(
        request=TransitionInput,
        responses=SessionOutput,
        parameters=[IDEMPOTENCY_HEADER],
    )
    def post(self, request, session_id):
        data = self.input_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            services.change_session(
                request.user.pk,
                session_id,
                self.action,
                data.validated_data,
                request.headers.get("Idempotency-Key"),
            )
        )


@extend_schema_view(
    post=extend_schema(
        request=FinishInput, responses=SessionOutput, parameters=[IDEMPOTENCY_HEADER]
    )
)
class FinishSessionView(SessionTransitionView):
    input_serializer = FinishInput
    action = "finish"


@extend_schema_view(
    post=extend_schema(
        request=CancelInput, responses=SessionOutput, parameters=[IDEMPOTENCY_HEADER]
    )
)
class CancelSessionView(SessionTransitionView):
    input_serializer = CancelInput
    action = "cancel"


class ProgressInput(TargetInput):
    action = serializers.ChoiceField(choices=ProgressCheckIn.Action)
    session_id = serializers.UUIDField(required=False)
    session_revision = serializers.IntegerField(min_value=1, required=False)
    reminder_revision = serializers.IntegerField(
        min_value=0,
        required=False,
        help_text="Supply the reminder_revision value from GET /reminders/{date} when responding to a notification.",
    )
    remaining_minutes = serializers.IntegerField(
        min_value=0, max_value=14400, allow_null=True, required=False
    )
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    check_in = CheckInSerializer(required=False)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        action = attrs["action"]
        actions = ProgressCheckIn.Action
        if ("check_in" in attrs) != (action == actions.ENERGY_CHANGED):
            raise serializers.ValidationError(
                {
                    "check_in": "Provide energy and budget only when recording an energy change."
                }
            )
        if action != actions.ENERGY_CHANGED and not {
            "task_id",
            "block_id",
            "session_id",
        }.intersection(attrs):
            raise serializers.ValidationError("Provide a task, block or session.")
        if "session_id" in attrs and not {
            "session_revision",
            "reminder_revision",
        }.intersection(attrs):
            raise serializers.ValidationError(
                {
                    "session_revision": "Provide the current session or reminder revision."
                }
            )
        if "remaining_minutes" in attrs and action not in (
            actions.NEED_MORE_TIME,
            actions.HARDER,
        ):
            raise serializers.ValidationError(
                {
                    "remaining_minutes": "Use need_more_time or harder_than_expected to update remaining work."
                }
            )
        return attrs


class ProgressOutput(serializers.Serializer):
    id = serializers.UUIDField()
    action = serializers.ChoiceField(choices=ProgressCheckIn.Action)
    task_id = serializers.UUIDField(allow_null=True)
    plan_id = serializers.UUIDField(allow_null=True)
    block_id = serializers.UUIDField(allow_null=True)
    recorded_at = serializers.DateTimeField()
    base_revision = serializers.IntegerField()
    remaining_minutes = serializers.IntegerField(allow_null=True)
    reason = serializers.CharField(allow_blank=True)
    hints = serializers.ListField(child=serializers.CharField())
    session = SessionOutput(allow_null=True)


class ProgressView(APIView):
    @extend_schema(
        request=ProgressInput,
        responses={201: ProgressOutput},
        parameters=[IDEMPOTENCY_HEADER],
    )
    def post(self, request):
        data = ProgressInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            progress.record_progress(
                request.user.pk,
                data.validated_data,
                request.headers.get("Idempotency-Key"),
            ),
            status=201,
        )


class ReminderItem(serializers.Serializer):
    task_id = serializers.UUIDField()
    plan_id = serializers.UUIDField(allow_null=True)
    block_id = serializers.UUIDField(allow_null=True)
    session_id = serializers.UUIDField(allow_null=True)
    session_revision = serializers.IntegerField(allow_null=True)
    outcome = serializers.CharField(
        help_text="Elapsed blocks without an explicit outcome have awaiting_feedback status."
    )
    eligible = serializers.BooleanField()
    cadence_anchor = serializers.DateTimeField(allow_null=True)
    target_end = serializers.DateTimeField(allow_null=True)
    planned_start = serializers.DateTimeField(allow_null=True)
    planned_end = serializers.DateTimeField(allow_null=True)
    started_at = serializers.DateTimeField(allow_null=True)
    ended_at = serializers.DateTimeField(allow_null=True)
    task_deadline = serializers.DateTimeField(allow_null=True)
    deadline_overdue = serializers.BooleanField()
    reported_missed = serializers.BooleanField()
    planned_after_deadline = serializers.BooleanField()


class RestWindow(serializers.Serializer):
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()


class ReminderOutput(serializers.Serializer):
    date = serializers.DateField()
    timezone = serializers.CharField()
    server_time = serializers.DateTimeField()
    plan_id = serializers.UUIDField(allow_null=True)
    plan_revision = serializers.IntegerField(allow_null=True)
    reminder_revision = serializers.IntegerField()
    enabled = serializers.BooleanField()
    cadence_minutes = serializers.IntegerField()
    morning_time = serializers.TimeField(allow_null=True)
    rest_windows = RestWindow(
        many=True,
        help_text="Avoid scheduling local notifications inside these known breaks.",
    )
    blocks = ReminderItem(many=True)
    extra_session = ReminderItem(allow_null=True)


class ReminderView(APIView):
    @extend_schema(responses=ReminderOutput)
    def get(self, request, date):
        return Response(reminders.read_reminders(request.user.pk, selected_date(date)))
