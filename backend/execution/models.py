import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class StudySession(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active"
        PAUSED = "paused"
        FINISHED = "finished"
        INCOMPLETE = "incomplete"
        CANCELLED = "cancelled"

    class Source(models.TextChoices):
        MEASURED = "measured"
        SELF_REPORTED = "self_reported"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    task = models.ForeignKey("study.StudyTask", on_delete=models.CASCADE)
    block = models.ForeignKey(
        "planning.PlanBlock", null=True, on_delete=models.SET_NULL
    )
    status = models.CharField(max_length=10, choices=Status)
    source = models.CharField(max_length=13, choices=Source)
    revision = models.PositiveIntegerField(default=1)
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    work_date = models.DateField()
    timezone = models.CharField(max_length=64)
    active_minutes = models.PositiveIntegerField(null=True)
    completed_task = models.BooleanField(default=False)
    remaining_minutes = models.PositiveIntegerField(null=True)
    original_estimate_minutes = models.PositiveIntegerField()
    estimate_minutes = models.PositiveIntegerField()
    planned_start = models.DateTimeField(null=True)
    planned_end = models.DateTimeField(null=True)
    planned_minutes = models.PositiveIntegerField(null=True)
    activity_type = models.CharField(max_length=60)
    subject = models.CharField(max_length=120, blank=True)
    load = models.CharField(max_length=8)
    reported_load = models.CharField(max_length=8, blank=True)
    energy = models.CharField(max_length=6, blank=True)
    reason = models.CharField(max_length=1000, blank=True)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner"],
                condition=Q(status__in=["active", "paused"]),
                name="unique_open_study_session",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="session_end_not_before_start",
            ),
        ]
        indexes = [models.Index(fields=["owner", "work_date"])]


OPEN_STATUSES = (StudySession.Status.ACTIVE, StudySession.Status.PAUSED)


class SessionPause(models.Model):
    session = models.ForeignKey(
        StudySession, related_name="pauses", on_delete=models.CASCADE
    )
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["started_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["session"],
                condition=Q(ended_at__isnull=True),
                name="unique_open_study_pause",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="pause_end_not_before_start",
            ),
        ]


class ProgressCheckIn(models.Model):
    class Action(models.TextChoices):
        ON_TRACK = "on_track"
        COMPLETED = "completed"
        NEED_MORE_TIME = "need_more_time"
        NOT_STARTED = "not_started"
        NEED_BREAK = "need_break"
        HARDER = "harder_than_expected"
        ENERGY_CHANGED = "energy_changed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    task = models.ForeignKey("study.StudyTask", null=True, on_delete=models.CASCADE)
    block = models.ForeignKey(
        "planning.PlanBlock", null=True, on_delete=models.SET_NULL
    )
    session = models.ForeignKey(StudySession, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=24, choices=Action)
    recorded_at = models.DateTimeField(auto_now_add=True)
    remaining_minutes = models.PositiveIntegerField(null=True)
    reason = models.CharField(max_length=1000, blank=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "recorded_at"])]
