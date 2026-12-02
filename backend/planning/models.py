import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class PlanRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    timezone = models.CharField(max_length=64)
    number = models.PositiveIntegerField()
    active = models.BooleanField(default=True)
    source = models.CharField(max_length=12)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "day", "number"], name="unique_plan_revision"
            ),
            models.UniqueConstraint(
                fields=["owner", "day"],
                condition=Q(active=True),
                name="unique_active_plan",
            ),
        ]


class PlanBlock(models.Model):
    plan = models.ForeignKey(
        PlanRevision, related_name="blocks", on_delete=models.CASCADE
    )
    allocation_id = models.UUIDField(default=uuid.uuid4)
    task = models.ForeignKey("study.StudyTask", null=True, on_delete=models.SET_NULL)
    task_title = models.CharField(max_length=200, blank=True)
    load = models.CharField(max_length=8, blank=True)
    start = models.DateTimeField()
    end = models.DateTimeField()
    planned_minutes = models.PositiveIntegerField()
    locked = models.BooleanField(default=False)

    class Meta:
        ordering = ["start"]
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "allocation_id"], name="unique_plan_allocation"
            )
        ]


class PlanProposal(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        CONFIRMED = "confirmed"
        REJECTED = "rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    timezone = models.CharField(max_length=64)
    base_revision = models.PositiveBigIntegerField()
    source = models.CharField(max_length=12)
    candidates = models.JSONField(default=list)
    proposed_changes = models.JSONField(default=list)
    status = models.CharField(max_length=9, choices=Status, default=Status.PENDING)
    expires_at = models.DateTimeField()


class IdempotentWrite(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    operation = models.CharField(max_length=64)
    key = models.CharField(max_length=128)
    digest = models.CharField(max_length=64)
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "operation", "key"], name="unique_idempotent_write"
            )
        ]
