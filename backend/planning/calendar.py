from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from study.models import StudyTask
from study.time_windows import day_bounds

from .models import PlanBlock


class CalendarRange(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()

    def validate(self, attrs):
        if not 0 <= (attrs["end"] - attrs["start"]).days < 42:
            raise ValidationError("Choose an inclusive range of up to 42 days.")
        return attrs


class CalendarEntry(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField()
    kind = serializers.ChoiceField(choices=["block", "break", "task", "series"])
    status = serializers.ChoiceField(choices=StudyTask.Status.choices, allow_null=True)
    start = serializers.DateTimeField(allow_null=True)
    end = serializers.DateTimeField(allow_null=True)
    deadline = serializers.DateTimeField(allow_null=True)


class CalendarDay(serializers.Serializer):
    date = serializers.DateField()
    entries = CalendarEntry(many=True)


class CalendarOutput(serializers.Serializer):
    timezone = serializers.CharField()
    days = CalendarDay(many=True)


class CalendarView(APIView):
    @extend_schema(parameters=[CalendarRange], responses=CalendarOutput)
    def get(self, request):
        query = CalendarRange(data=request.query_params)
        query.is_valid(raise_exception=True)
        start, end = (query.validated_data[key] for key in ("start", "end"))
        zone = ZoneInfo(request.user.timezone)
        try:
            lower, _ = day_bounds(start, zone.key)
            _, upper = day_bounds(end, zone.key)
        except (OverflowError, ValueError) as error:
            raise ValidationError(
                "Choose dates within the supported calendar."
            ) from error

        entries = defaultdict(list)
        scheduled_tasks = set()
        blocks = (
            PlanBlock.objects.filter(
                plan__owner=request.user,
                plan__active=True,
                plan__day__range=(start, end),
            )
            .exclude(task__status=StudyTask.Status.ARCHIVED)
            .select_related("plan", "task")
        )
        for block in blocks:
            scheduled_tasks.add((block.plan.day, block.task_id))
            entries[block.plan.day].append(
                {
                    "id": block.allocation_id,
                    "title": block.task_title if block.task_id else "Break",
                    "kind": "block" if block.task_id else "break",
                    "status": block.task.status if block.task else None,
                    "start": block.start,
                    "end": block.end,
                    "deadline": None,
                }
            )

        tasks = (
            StudyTask.objects.filter(owner=request.user)
            .filter(
                Q(series_day__range=(start, end))
                | Q(series_day__isnull=True, deadline__gte=lower, deadline__lt=upper)
            )
            .exclude(status=StudyTask.Status.ARCHIVED)
            .order_by("deadline", "id")
        )
        for task in tasks:
            day = task.series_day or task.deadline.astimezone(zone).date()
            if (day, task.pk) in scheduled_tasks:
                continue
            series_end = task.deadline
            series_start = None
            # Timed assistant series store the slot end as a minute-aligned
            # deadline. Untimed series use an end-of-day value with seconds.
            if (
                task.series_day
                and series_end
                and not (series_end.second or series_end.microsecond)
                and task.original_estimate_minutes
            ):
                begin = series_end - timedelta(minutes=task.original_estimate_minutes)
                if (
                    begin.astimezone(zone).date()
                    == series_end.astimezone(zone).date()
                    == day
                ):
                    series_start = begin
            entries[day].append(
                {
                    "id": task.pk,
                    "title": task.title,
                    "kind": "series" if task.series_day else "task",
                    "status": task.status,
                    "start": series_start,
                    "end": series_end if series_start else None,
                    "deadline": None if task.series_day else task.deadline,
                }
            )

        days = [
            start + timedelta(days=offset) for offset in range((end - start).days + 1)
        ]
        return Response(
            CalendarOutput(
                {
                    "timezone": zone.key,
                    "days": [{"date": day, "entries": entries[day]} for day in days],
                }
            ).data
        )
