from datetime import date, datetime, time, timedelta
from datetime import timezone as datetime_timezone
from zoneinfo import ZoneInfo

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.mixins import (
    CreateModelMixin,
    ListModelMixin,
    RetrieveModelMixin,
    UpdateModelMixin,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Availability, DailyCheckIn, StudyTask
from .services import advance_revision, lock_account, set_task_status, write_check_in
from .time_windows import (
    effective_windows,
    encode_windows,
    merge,
    parse_instant,
    parse_window,
)


class TaskSerializer(serializers.ModelSerializer):
    estimate_minutes = serializers.IntegerField(min_value=1, max_value=14400)
    remaining_minutes = serializers.IntegerField(
        min_value=0, max_value=14400, allow_null=True, required=False
    )
    deadline = serializers.CharField(allow_null=True, required=False)

    class Meta:
        model = StudyTask
        fields = (
            "id",
            "title",
            "description",
            "subject",
            "activity_type",
            "priority",
            "load",
            "status",
            "original_estimate_minutes",
            "estimate_minutes",
            "remaining_minutes",
            "deadline",
            "deadline_missed",
            "allow_split",
            "completed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "status",
            "original_estimate_minutes",
            "completed_at",
            "created_at",
            "updated_at",
        )

    def validate_deadline(self, value):
        if value is None:
            return None
        try:
            return parse_instant(value)
        except ValueError as error:
            raise ValidationError(str(error)) from error

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["deadline"] = instance.deadline.isoformat() if instance.deadline else None
        return data

    def create(self, validated_data):
        estimate = validated_data["estimate_minutes"]
        validated_data.setdefault("remaining_minutes", estimate)
        return super().create({**validated_data, "original_estimate_minutes": estimate})


class DailyTaskSeriesInput(serializers.Serializer):
    start_date = serializers.DateField()
    weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=7),
        required=False,
        allow_empty=False,
    )
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(
        max_length=4000, required=False, allow_blank=True, default=""
    )
    subject = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default=""
    )
    activity_type = serializers.CharField(
        max_length=60, required=False, default="other"
    )
    priority = serializers.ChoiceField(
        choices=StudyTask.Priority.choices,
        required=False,
        default=StudyTask.Priority.NORMAL,
    )
    load = serializers.ChoiceField(
        choices=StudyTask.Load.choices,
        required=False,
        default=StudyTask.Load.MEDIUM,
    )
    estimate_minutes = serializers.IntegerField(min_value=1, max_value=14400)
    allow_split = serializers.BooleanField(required=False, default=True)

    def validate_weekdays(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Weekdays must not contain duplicates.")
        return value


class DailyTaskSeriesView(APIView):
    @extend_schema(
        request=DailyTaskSeriesInput, responses={201: TaskSerializer(many=True)}
    )
    @transaction.atomic
    def post(self, request):
        account = lock_account(request.user.pk)
        data = DailyTaskSeriesInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        start = values.pop("start_date")
        weekdays = values.pop("weekdays", None)
        estimate = values.pop("estimate_minutes")
        try:
            ZoneInfo(account.timezone)
            if start < timezone.localdate(timezone=ZoneInfo(account.timezone)):
                raise ValueError
            dates = [start + timedelta(days=offset) for offset in range(365)]
        except (ValueError, OverflowError) as error:
            raise ValidationError(
                {"start_date": "Choose a valid date from today onward."}
            ) from error
        if weekdays is not None:
            weekday_set = set(weekdays)
            dates = [day for day in dates if day.isoweekday() in weekday_set]
        tasks = StudyTask.objects.bulk_create(
            [
                StudyTask(
                    owner=account,
                    series_day=day,
                    original_estimate_minutes=estimate,
                    estimate_minutes=estimate,
                    remaining_minutes=estimate,
                    deadline=datetime.combine(
                        day, time.max, tzinfo=datetime_timezone.utc
                    ),
                    **values,
                )
                for day in dates
            ]
        )
        advance_revision(account)
        return Response(TaskSerializer(tasks, many=True).data, status=201)


class TaskPagination(PageNumberPagination):
    page_size = 30


class TaskViewSet(
    CreateModelMixin,
    ListModelMixin,
    RetrieveModelMixin,
    UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = TaskSerializer
    pagination_class = TaskPagination
    lookup_value_converter = "uuid"
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StudyTask.objects.none()
        result = StudyTask.objects.filter(owner=self.request.user).order_by(
            "deadline", "id"
        )
        status = self.request.query_params.get("status")
        if self.action == "list" and status:
            if status not in StudyTask.Status.values:
                raise ValidationError({"status": "Unknown task status."})
            result = result.filter(status=status)
        return result

    @extend_schema(
        parameters=[OpenApiParameter("status", str, enum=StudyTask.Status.values)]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        account = lock_account(self.request.user.pk)
        serializer.save(owner=account)
        advance_revision(account)

    @transaction.atomic
    def perform_update(self, serializer):
        account = lock_account(self.request.user.pk)
        serializer.instance = self.get_object()
        serializer.save()
        advance_revision(account)

    @transaction.atomic
    def change_status(self, request, requested_action):
        account = lock_account(request.user.pk)
        task = set_task_status(self.get_object(), requested_action)
        advance_revision(account)
        return Response(self.get_serializer(task).data)

    @extend_schema(request=None, responses=TaskSerializer)
    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self.change_status(request, "complete")

    @extend_schema(request=None, responses=TaskSerializer)
    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        return self.change_status(request, "reopen")

    @extend_schema(request=None, responses=TaskSerializer)
    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        return self.change_status(request, "archive")


def selected_date(value, account=None):
    try:
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError
    except ValueError as error:
        raise ValidationError({"date": "Use a date in YYYY-MM-DD format."}) from error
    if account is not None:
        today = timezone.localdate(timezone=ZoneInfo(account.timezone))
        if not today <= day <= today + timedelta(days=7):
            raise ValidationError(
                {"date": "Choose today or one of the next seven local dates."}
            )
    return day


class WindowSerializer(serializers.Serializer):
    start = serializers.CharField()
    end = serializers.CharField()


class AvailabilityInput(serializers.Serializer):
    free = WindowSerializer(many=True, max_length=50, required=False)
    busy = WindowSerializer(many=True, max_length=50, required=False, default=list)


class AvailabilityOutput(AvailabilityInput):
    date = serializers.DateField()
    timezone = serializers.CharField()
    confirmed = serializers.BooleanField()
    effective = WindowSerializer(many=True)


class AvailabilityView(APIView):
    @staticmethod
    def payload(day, account, row):
        return {
            "date": day.isoformat(),
            "timezone": row.timezone if row else account.timezone,
            "confirmed": row is not None,
            "free": row.free
            if row
            else encode_windows(effective_windows(None, day, account.timezone)),
            "busy": row.busy if row else [],
            "effective": encode_windows(effective_windows(row, day, account.timezone)),
        }

    @extend_schema(responses=AvailabilityOutput)
    def get(self, request, date):
        day = selected_date(date)
        row = Availability.objects.filter(owner=request.user, day=day).first()
        return Response(self.payload(day, request.user, row))

    @extend_schema(request=AvailabilityInput, responses=AvailabilityOutput)
    @transaction.atomic
    def put(self, request, date):
        account = lock_account(request.user.pk)
        day = selected_date(date, account)
        data = AvailabilityInput(data=request.data)
        data.is_valid(raise_exception=True)
        windows = {}
        for kind, entries in data.validated_data.items():
            try:
                windows[kind] = encode_windows(
                    merge(parse_window(w, day, account.timezone) for w in entries)
                )
            except ValueError as error:
                raise ValidationError({kind: str(error)}) from error
        windows.setdefault(
            "free", encode_windows(effective_windows(None, day, account.timezone))
        )
        row, _ = Availability.objects.update_or_create(
            owner=account, day=day, defaults={"timezone": account.timezone, **windows}
        )
        advance_revision(account)
        return Response(self.payload(day, account, row))


class CheckInSerializer(serializers.ModelSerializer):
    high_focus_minutes = serializers.IntegerField(min_value=0, max_value=1440)

    class Meta:
        model = DailyCheckIn
        fields = ("day", "energy", "high_focus_minutes", "note")
        read_only_fields = ("day",)


class CheckInView(APIView):
    @extend_schema(responses=CheckInSerializer)
    def get(self, request, date):
        row = get_object_or_404(
            DailyCheckIn, owner=request.user, day=selected_date(date)
        )
        return Response(CheckInSerializer(row).data)

    @extend_schema(request=CheckInSerializer, responses=CheckInSerializer)
    @transaction.atomic
    def put(self, request, date):
        account = lock_account(request.user.pk)
        day = selected_date(date, account)
        data = CheckInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = write_check_in(account, day, data.validated_data)
        advance_revision(account)
        return Response(CheckInSerializer(row).data)
