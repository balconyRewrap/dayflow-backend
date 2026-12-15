from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from planning.models import PlanRevision
from study.models import StudyTask
from study.services import lock_account

from .models import OPEN_STATUSES, ProgressCheckIn, StudySession
from .planning import remaining_planned_seconds
from .services import iso


def block_outcome(block, session, recorded_outcome, now):
    if session:
        return session.status
    if recorded_outcome is not None:
        return recorded_outcome.action
    return "awaiting_feedback" if block.end <= now else "scheduled"


def anchors(session, feedback, now):
    pause = session.pauses.last()
    anchor = (pause.ended_at or pause.started_at) if pause else session.started_at
    if feedback and feedback.recorded_at > anchor:
        anchor = feedback.recorded_at
    remaining = remaining_planned_seconds(session, now)
    target_end = now + timedelta(seconds=remaining) if remaining else None
    return {"cadence_anchor": iso(anchor), "target_end": iso(target_end)}


def reminder_item(block, session, feedback, account, now, recorded_outcome=None):
    task = block.task if block else session.task
    state = (
        "completed"
        if task.status == StudyTask.Status.COMPLETED
        else block_outcome(block, session, recorded_outcome, now)
    )
    eligible = (
        account.reminders_enabled
        and task.status
        in (
            StudyTask.Status.PENDING,
            StudyTask.Status.IN_PROGRESS,
        )
        and state in ("scheduled", StudySession.Status.ACTIVE)
    )
    item = {
        "task_id": str(task.pk),
        "plan_id": str(block.plan_id) if block else None,
        "block_id": str(block.allocation_id) if block else None,
        "session_id": str(session.pk) if session else None,
        "session_revision": session.revision if session else None,
        "outcome": state,
        "eligible": eligible,
        "planned_start": iso(block.start if block else None),
        "planned_end": iso(block.end if block else None),
        "started_at": iso(session.started_at if session else None),
        "ended_at": iso(session.ended_at if session else None),
        "task_deadline": iso(task.deadline),
        "deadline_overdue": task.deadline is not None
        and task.deadline <= now
        and task.status
        in (
            StudyTask.Status.PENDING,
            StudyTask.Status.IN_PROGRESS,
        ),
        "reported_missed": task.deadline_missed,
        "planned_after_deadline": bool(
            block and task.deadline and block.end > task.deadline
        ),
        "cadence_anchor": None,
        "target_end": None,
    }
    if state == StudySession.Status.ACTIVE:
        if feedback and feedback.session_id != session.pk:
            feedback = None
        item.update(anchors(session, feedback, now))
    elif state == "scheduled":
        item["cadence_anchor"] = iso(
            max(block.start, feedback.recorded_at) if feedback else block.start
        )
        item["target_end"] = iso(block.end)
    return item


def reminder_payload(account, day, now):
    plan = PlanRevision.objects.filter(owner=account, day=day, active=True).first()
    today = timezone.localdate(now, ZoneInfo(account.timezone))
    blocks = list(plan.blocks.select_related("task")) if plan else []
    study = [block for block in blocks if block.task]
    allocation_ids = {block.allocation_id for block in study}
    session_lookup = Q(block__allocation_id__in=allocation_ids)
    if day == today:
        session_lookup |= Q(status__in=OPEN_STATUSES)
    sessions = (
        StudySession.objects.filter(session_lookup, owner=account)
        .select_related("task", "block")
        .prefetch_related("pauses")
        .order_by("recorded_at", "id")
    )
    active = next(
        (session for session in sessions if session.status in OPEN_STATUSES), None
    )
    if active and active.block_id and active.block.allocation_id in allocation_ids:
        active = None
    session_by_allocation = {
        session.block.allocation_id: session for session in sessions if session.block_id
    }
    feedback_lookup = Q(block__allocation_id__in=allocation_ids)
    if active:
        feedback_lookup |= Q(session=active)
    reports = (
        ProgressCheckIn.objects.filter(feedback_lookup, owner=account)
        .select_related("block")
        .order_by("recorded_at", "id")
    )
    feedback_by_allocation = {
        report.block.allocation_id: report for report in reports if report.block_id
    }
    outcomes = {
        report.block.allocation_id: report
        for report in reports
        if report.block_id
        and report.action
        in (ProgressCheckIn.Action.COMPLETED, ProgressCheckIn.Action.NOT_STARTED)
    }
    return {
        "date": day.isoformat(),
        "timezone": plan.timezone if plan else account.timezone,
        "server_time": now.isoformat(),
        "plan_id": str(plan.pk) if plan else None,
        "plan_revision": plan.number if plan else None,
        "reminder_revision": account.planning_revision,
        "enabled": account.reminders_enabled,
        "cadence_minutes": account.reminder_minutes,
        "morning_time": iso(account.morning_reminder_time),
        "rest_windows": [
            {"start": iso(block.start), "end": iso(block.end)}
            for block in blocks
            if not block.task_id
        ],
        "blocks": [
            reminder_item(
                block,
                session_by_allocation.get(block.allocation_id),
                feedback_by_allocation.get(block.allocation_id),
                account,
                now,
                outcomes.get(block.allocation_id),
            )
            for block in study
            if block.task.status != StudyTask.Status.ARCHIVED
            or block.allocation_id in session_by_allocation
        ],
        "extra_session": reminder_item(
            None,
            active,
            next(
                (
                    report
                    for report in reversed(reports)
                    if report.session_id == active.pk
                ),
                None,
            ),
            account,
            now,
        )
        if active
        else None,
    }


@transaction.atomic
def read_reminders(account_id, day):
    return reminder_payload(lock_account(account_id), day, timezone.now())
