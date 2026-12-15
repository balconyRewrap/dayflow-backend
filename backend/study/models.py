import uuid

from django.conf import settings
from django.db import models


class StudyTask(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        IN_PROGRESS = "in_progress"
        COMPLETED = "completed"
        ARCHIVED = "archived"

    class Load(models.TextChoices):
        LOW = "low"
        MEDIUM = "medium"
        HIGH = "high"

    class Priority(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, max_length=4000)
    subject = models.CharField(max_length=120, blank=True)
    activity_type = models.CharField(max_length=60, default="other")
    priority = models.CharField(max_length=8, choices=Priority, default=Priority.NORMAL)
    load = models.CharField(max_length=8, choices=Load, default=Load.MEDIUM)
    status = models.CharField(max_length=12, choices=Status, default=Status.PENDING)
    original_estimate_minutes = models.PositiveIntegerField()
    estimate_minutes = models.PositiveIntegerField()
    remaining_minutes = models.PositiveIntegerField(null=True)
    series_day = models.DateField(null=True, blank=True)
    deadline = models.DateTimeField(null=True, blank=True)
    deadline_missed = models.BooleanField(default=False)
    allow_split = models.BooleanField(default=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "status", "deadline"])]


class Availability(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    timezone = models.CharField(max_length=64)
    free = models.JSONField(default=list)
    busy = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "day"], name="unique_availability_day"
            )
        ]


class DailyCheckIn(models.Model):
    class Energy(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    energy = models.CharField(max_length=6, choices=Energy)
    high_focus_minutes = models.PositiveSmallIntegerField()
    note = models.TextField(blank=True, max_length=1000)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "day"], name="unique_checkin_day")
        ]
