from datetime import timedelta
from zoneinfo import ZoneInfo

from config.api import Conflict
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from planning.idempotency import idempotent_write
from planning.models import PlanBlock
from rest_framework.exceptions import ValidationError
from study.models import DailyCheckIn, StudyTask
from study.services import advance_revision, lock_account, set_task_status
from study.time_windows import subtract

from .models import OPEN_STATUSES, SessionPause, StudySession

WRITABLE_TASK_STATES = (StudyTask.Status.PENDING, StudyTask.Status.IN_PROGRESS)


def event_time(data, now):
    """Accept a recent device event and clamp small positive clock skew to server time."""
    stamp = data.get("occurred_at", now)
    if not now - timedelta(minutes=5) <= stamp <= now + timedelta(seconds=30):
        raise ValidationError(
            {"occurred_at": "Use a recent timestamp or omit it to use server time."}
        )
    return min(stamp, now)


def idempotency_data(data):
    if "occurred_at" not in data:
        return data
    return {**data, "occurred_at": data["occurred_at"].isoformat()}


def active_seconds(session, now, lower=None, upper=None):
    if session.source == StudySession.Source.SELF_REPORTED:
        return session.active_minutes * 60
    begin = session.started_at
    end = session.ended_at or now
    if lower is not None:
        begin = max(begin, lower)
    if upper is not None:
        end = min(end, upper)
    if begin >= end:
        return 0
    active = subtract(
        [(begin, end)],
        [(p.started_at, p.ended_at or now) for p in session.pauses.all()],
    )
    return sum((stop - start).total_seconds() for start, stop in active)


def session_payload(session, account, now):
    block = session.block
    return {
        "id": str(session.pk),
        "task_id": str(session.task_id),
        "plan_id": str(block.plan_id) if block else None,
        "block_id": str(block.allocation_id) if block else None,
        "status": session.status,
        "source": session.source,
        "session_revision": session.revision,
        "base_revision": account.planning_revision,
        "server_time": now.isoformat(),
        "started_at": iso(session.started_at),
        "ended_at": iso(session.ended_at),
        "work_date": session.work_date.isoformat(),
        "timezone": session.timezone,
        "active_minutes": session.active_minutes
        if session.active_minutes is not None
        else int(active_seconds(session, now) // 60),
        "completed_task": session.completed_task,
        "remaining_minutes": session.remaining_minutes,
        "original_estimate_minutes": session.original_estimate_minutes,
        "estimate_minutes": session.estimate_minutes,
        "planned_start": iso(session.planned_start),
        "planned_end": iso(session.planned_end),
        "planned_minutes": session.planned_minutes,
        "started_late": after(session.started_at, session.planned_start),
        "ended_late": after(session.ended_at, session.planned_end),
        "ended_early": after(session.planned_end, session.ended_at),
        "activity_type": session.activity_type,
        "subject": session.subject,
        "load": session.load,
        "reported_load": session.reported_load or None,
        "energy": session.energy or None,
        "reason": session.reason,
        "pauses": [
            {"started_at": p.started_at.isoformat(), "ended_at": iso(p.ended_at)}
            for p in session.pauses.all()
        ],
    }


def iso(value):
    return value.isoformat() if value is not None else None


def after(actual, planned):
    return actual > planned if actual is not None and planned is not None else None


def owned_session(account, session_id):
    return get_object_or_404(
        StudySession.objects.select_related("task", "block"),
        owner=account,
        pk=session_id,
    )


def current_block(account, plan_id, allocation_id):
    block = get_object_or_404(
        PlanBlock.objects.select_related("plan", "task"),
        plan_id=plan_id,
        allocation_id=allocation_id,
        task__owner=account,
        plan__owner=account,
    )
    if not block.plan.active:
        raise Conflict("The plan changed. Reload the current plan.", code="stale_plan")
    return block


def check_task_reference(task_id, task):
    if task_id is not None and str(task.pk) != str(task_id):
        raise ValidationError({"task_id": "Use the task linked to the study block."})


def writable_task(task):
    if task.status not in WRITABLE_TASK_STATES:
        raise Conflict("Open the task before recording study.", code="task_closed")


def snapshot_fields(account, task, block, work_date, data):
    entry = DailyCheckIn.objects.filter(owner=account, day=work_date).first()
    return {
        "owner": account,
        "task": task,
        "block": block,
        "work_date": work_date,
        "timezone": account.timezone,
        "remaining_minutes": task.remaining_minutes,
        "original_estimate_minutes": task.original_estimate_minutes,
        "estimate_minutes": task.estimate_minutes,
        "planned_start": block.start if block else None,
        "planned_end": block.end if block else None,
        "planned_minutes": block.planned_minutes if block else None,
        "activity_type": task.activity_type,
        "subject": task.subject,
        "load": task.load,
        "reported_load": data.get("reported_load", ""),
        "energy": data.get("energy", entry.energy if entry else ""),
        "reason": data.get("reason", ""),
    }


def update_task_outcome(task, complete, remaining):
    if task.status not in WRITABLE_TASK_STATES:
        return
    if complete:
        set_task_status(task, "complete")
    else:
        task.status = StudyTask.Status.IN_PROGRESS
        task.remaining_minutes = remaining
        task.save(update_fields=["status", "remaining_minutes", "updated_at"])


def lock_task(account, task_id):
    return get_object_or_404(
        StudyTask.objects.select_for_update(), owner=account, pk=task_id
    )


def outcome_remaining(task, complete, data):
    if complete:
        return 0
    if data.get("preserve_remaining"):
        return task.remaining_minutes
    return data.get("remaining_minutes")


def resolve_study_target(account, data):
    block = (
        current_block(account, data["plan_id"], data["block_id"])
        if "block_id" in data
        else None
    )
    task = lock_task(account, block.task_id if block else data["task_id"])
    if block is not None:
        check_task_reference(data.get("task_id"), task)
    writable_task(task)
    return task, block


@transaction.atomic
def create_session(account_id, data, key, *, retrospective=False):
    account = lock_account(account_id)

    def write():
        now = timezone.now()
        task, block = resolve_study_target(account, data)
        if retrospective:
            session = report_session(account, task, block, data, now)
        else:
            session = start_session(account, task, block, data, now)
        advance_revision(account)
        return session_payload(session, account, now)

    return idempotent_write(
        account,
        "self_report_session" if retrospective else "start_session",
        key,
        idempotency_data(data),
        write,
    )


def start_session(account, task, block, data, now):
    stamp = event_time(data, now)
    today = timezone.localdate(now, ZoneInfo(account.timezone))
    if block and block.plan.day != today:
        raise Conflict("Choose a study block for today.", code="inactive_block")
    if StudySession.objects.filter(owner=account, status__in=OPEN_STATUSES).exists():
        raise Conflict("Finish the open study session first.", code="session_open")
    if StudySession.objects.filter(owner=account, ended_at__gt=stamp).exists():
        raise ValidationError({"occurred_at": "The start overlaps another session."})
    work_date = timezone.localdate(stamp, ZoneInfo(account.timezone))
    session = StudySession.objects.create(
        **snapshot_fields(account, task, block, work_date, data),
        source=StudySession.Source.MEASURED,
        status=StudySession.Status.ACTIVE,
        started_at=stamp,
    )
    update_task_outcome(task, False, task.remaining_minutes)
    return session


def report_session(account, task, block, data, now):
    work_date = (
        data.get("work_date")
        or (block.plan.day if block else None)
        or timezone.localdate(now, ZoneInfo(account.timezone))
    )
    if work_date > timezone.localdate(now, ZoneInfo(account.timezone)):
        raise ValidationError({"work_date": "Choose today or an earlier date."})
    if block and work_date != block.plan.day:
        raise ValidationError({"work_date": "Use the date of the linked study block."})
    if StudySession.objects.filter(
        owner=account, task=task, status__in=OPEN_STATUSES
    ).exists():
        raise Conflict(
            "Finish the open session for this task first.", code="session_open"
        )
    outcome = data["outcome"]
    complete = outcome == "task_completed"
    remaining = outcome_remaining(task, complete, data)
    fields = snapshot_fields(account, task, block, work_date, data)
    fields["remaining_minutes"] = remaining
    session = StudySession.objects.create(
        **fields,
        source=StudySession.Source.SELF_REPORTED,
        status=StudySession.Status.INCOMPLETE
        if outcome == "incomplete"
        else StudySession.Status.FINISHED,
        active_minutes=data["active_minutes"],
        completed_task=complete,
    )
    update_task_outcome(task, complete, remaining)
    return session


@transaction.atomic
def change_session(account_id, session_id, action, data, key):
    account = lock_account(account_id)

    def write():
        now = timezone.now()
        session = owned_session(account, session_id)
        if action == "finish":
            session.task = lock_task(account, session.task_id)
        apply_transition(session, action, data, now)
        advance_revision(account)
        return session_payload(session, account, now)

    return idempotent_write(
        account,
        f"session_{action}",
        key,
        idempotency_data({"session_id": str(session_id), **data}),
        write,
    )


def apply_transition(session, action, data, now):
    if session.revision != data["session_revision"]:
        raise Conflict("Reload the current session.", code="stale_session")
    status = StudySession.Status
    allowed = {"pause": (status.ACTIVE,), "resume": (status.PAUSED,)}
    if session.status not in allowed.get(action, OPEN_STATUSES):
        raise Conflict(
            "This action is invalid for the current session.", code="session_state"
        )
    stamp = event_time(data, now)
    last_pause = session.pauses.last()
    last_event = (
        (last_pause.ended_at or last_pause.started_at)
        if last_pause
        else session.started_at
    )
    if stamp < last_event:
        raise ValidationError(
            {"occurred_at": "The timestamp precedes the last session event."}
        )
    if action == "pause":
        SessionPause.objects.create(session=session, started_at=stamp)
        session.status = status.PAUSED
    else:
        if session.status == status.PAUSED:
            last_pause.ended_at = stamp
            last_pause.save(update_fields=["ended_at"])
        if action == "resume":
            session.status = status.ACTIVE
        else:
            end_session(session, action, stamp, data)
    session.revision += 1
    session.save()


def end_session(session, action, stamp, data):
    session.ended_at = stamp
    session.active_minutes = int(active_seconds(session, stamp) // 60)
    session.reason = data.get("reason", session.reason)
    if action == "cancel":
        session.status = StudySession.Status.CANCELLED
        return
    session.reported_load = data.get("reported_load", session.reported_load)
    session.energy = data.get("energy", session.energy)
    outcome = data["outcome"]
    session.status = (
        StudySession.Status.INCOMPLETE
        if outcome == "incomplete"
        else StudySession.Status.FINISHED
    )
    session.completed_task = outcome == "task_completed"
    if session.completed_task and session.task.status == StudyTask.Status.ARCHIVED:
        raise Conflict(
            "Reopen the archived task before completing it.", code="task_closed"
        )
    session.remaining_minutes = outcome_remaining(
        session.task, session.completed_task, data
    )
    update_task_outcome(session.task, session.completed_task, session.remaining_minutes)
