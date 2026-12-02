from collections import defaultdict
from datetime import timedelta
from statistics import median

from django.db import transaction
from django.utils import timezone
from execution.models import StudySession
from planning.models import PlanProposal
from study.services import advance_revision, lock_account

from .models import Conversation

WINDOW_DAYS = 30
MIN_SAMPLES = 3


def learning_summary(account, now):
    if not account.use_history:
        return []
    cutoff = max(
        now - timedelta(days=WINDOW_DAYS),
        account.history_cleared_at or now - timedelta(days=WINDOW_DAYS),
    )
    sessions = StudySession.objects.filter(
        owner=account,
        task__status="completed",
        task__completed_at__gt=cutoff,
        task__completed_at__lte=now,
    ).order_by("recorded_at", "id")
    by_task = defaultdict(list)
    for session in sessions:
        by_task[session.task_id].append(session)
    groups = defaultdict(list)
    for rows in by_task.values():
        if sum(row.completed_task for row in rows) != 1:
            continue
        if any(
            row.recorded_at <= cutoff
            or row.recorded_at > now
            or row.status != StudySession.Status.FINISHED
            or not row.active_minutes
            or not row.original_estimate_minutes
            for row in rows
        ):
            continue
        if (
            len(
                {
                    (
                        row.source,
                        row.activity_type,
                        row.load,
                        row.original_estimate_minutes,
                    )
                    for row in rows
                }
            )
            != 1
        ):
            continue
        sample = rows[0]
        ratio = (
            sum(row.active_minutes for row in rows) / sample.original_estimate_minutes
        )
        groups[(sample.activity_type, sample.load, sample.source)].append(ratio)
    return [
        {
            "id": f"history-{index}",
            "activity_type": activity,
            "load": load,
            "source": source,
            "count": len(ratios),
            "median_ratio": round(median(ratios), 2),
        }
        for index, ((activity, load, source), ratios) in enumerate(
            sorted(groups.items()), 1
        )
        if len(ratios) >= MIN_SAMPLES
    ][:12]


@transaction.atomic
def clear_history(account_id):
    account = lock_account(account_id)
    account.history_cleared_at = timezone.now()
    account.save(update_fields=["history_cleared_at"])
    PlanProposal.objects.filter(owner=account, source="ai", status="pending").update(
        status="rejected"
    )
    Conversation.objects.filter(owner=account).delete()
    advance_revision(account)
