from accounts.models import Account
from django.utils import timezone

from .models import DailyCheckIn, StudyTask


def lock_account(account_id):
    return Account.objects.select_for_update().get(pk=account_id)


def advance_revision(account):
    account.planning_revision += 1
    account.save(update_fields=["planning_revision"])


def write_check_in(account, day, values):
    row, _ = DailyCheckIn.objects.update_or_create(
        owner=account, day=day, defaults=values
    )
    return row


def set_task_status(task, action):
    if action == "complete":
        task.status = StudyTask.Status.COMPLETED
        task.completed_at = task.completed_at or timezone.now()
        task.remaining_minutes = 0
    elif action == "reopen":
        task.status = StudyTask.Status.PENDING
        task.completed_at = None
        if task.remaining_minutes == 0:
            task.remaining_minutes = task.estimate_minutes
    elif action == "archive":
        task.status = StudyTask.Status.ARCHIVED
    task.save(
        update_fields=["status", "completed_at", "remaining_minutes", "updated_at"]
    )
    return task
