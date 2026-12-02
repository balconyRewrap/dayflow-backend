from zoneinfo import ZoneInfo

from config.api import Conflict
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from planning.idempotency import idempotent_write
from rest_framework.exceptions import ValidationError
from study.models import StudyTask
from study.services import (
    advance_revision,
    lock_account,
    set_task_status,
    write_check_in,
)

from .models import OPEN_STATUSES, ProgressCheckIn, StudySession
from .services import (
    apply_transition,
    check_task_reference,
    current_block,
    owned_session,
    session_payload,
    update_task_outcome,
    writable_task,
)

Action = ProgressCheckIn.Action
HINTS = {
    Action.COMPLETED: ["rest", "replan"],
    Action.NEED_MORE_TIME: ["extend", "replan"],
    Action.NOT_STARTED: ["replan"],
    Action.NEED_BREAK: ["rest"],
    Action.HARDER: ["replan"],
    Action.ENERGY_CHANGED: ["replan"],
}


def resolve_progress_target(account, data):
    session = (
        owned_session(account, data["session_id"]) if "session_id" in data else None
    )
    block = (
        current_block(account, data["plan_id"], data["block_id"])
        if "block_id" in data
        else None
    )
    if (
        session
        and block
        and (not session.block or session.block.allocation_id != block.allocation_id)
    ):
        raise ValidationError({"session_id": "Use a session for this study block."})
    block = block or (session.block if session else None)
    if session or block:
        task = session.task if session else block.task
        check_task_reference(data.get("task_id"), task)
    elif "task_id" in data:
        task = get_object_or_404(StudyTask, owner=account, pk=data["task_id"])
    else:
        task = None
    return task, block, session


def current_target_session(account, task, block):
    if not task:
        return None
    query = StudySession.objects.filter(
        owner=account, task=task, status__in=OPEN_STATUSES
    )
    if block:
        query = query.filter(
            Q(block__allocation_id=block.allocation_id) | Q(block__isnull=True)
        )
    return query.select_related("task", "block").first()


@transaction.atomic
def record_progress(account_id, data, key):
    account = lock_account(account_id)

    def write():
        now = timezone.now()
        action = data["action"]
        reminder_revision = data.get("reminder_revision")
        if (
            reminder_revision is not None
            and reminder_revision != account.planning_revision
        ):
            raise Conflict(
                "The reminder is no longer current. Reload your reminders.",
                code="stale_reminder",
            )
        task, block, session = resolve_progress_target(account, data)
        expected_session = data.get("session_revision")
        if (
            session
            and expected_session is not None
            and expected_session != session.revision
        ):
            raise Conflict("Reload the current session.", code="stale_session")
        if reminder_revision is not None and not block and not session:
            raise ValidationError(
                {"reminder_revision": "Choose a block or session for the reminder."}
            )
        if reminder_revision is not None and not account.reminders_enabled:
            raise Conflict("Reminders are disabled.", code="stale_reminder")
        if not session:
            session = current_target_session(account, task, block)
        if (
            session
            and expected_session is not None
            and expected_session != session.revision
        ):
            raise Conflict("Reload the current session.", code="stale_session")
        if action == Action.COMPLETED:
            other_open_session = current_target_session(account, task, None)
            if other_open_session and (
                not session or session.pk != other_open_session.pk
            ):
                raise Conflict(
                    "Complete the task through its open session.", code="stale_session"
                )
            complete_task(task, session, expected_session, reminder_revision, data, now)
        elif action == Action.NOT_STARTED:
            if session or (
                block
                and StudySession.objects.filter(
                    owner=account, block__allocation_id=block.allocation_id
                ).exists()
            ):
                raise Conflict(
                    "Study has already been recorded.", code="session_exists"
                )
        elif action in (Action.NEED_MORE_TIME, Action.HARDER):
            writable_task(task)
            if "remaining_minutes" in data:
                update_task_outcome(task, False, data["remaining_minutes"])
        if action == Action.ENERGY_CHANGED:
            day = timezone.localdate(now, ZoneInfo(account.timezone))
            write_check_in(account, day, data["check_in"])

        row = ProgressCheckIn.objects.create(
            owner=account,
            task=task,
            block=block,
            session=session,
            action=action,
            remaining_minutes=data.get("remaining_minutes"),
            reason=data.get("reason", ""),
        )
        advance_revision(account)
        return progress_payload(row, account, now)

    return idempotent_write(account, "record_progress", key, data, write)


def complete_task(task, session, expected_session, reminder_revision, data, now):
    if task.status == StudyTask.Status.ARCHIVED:
        writable_task(task)
    if session and session.status in OPEN_STATUSES:
        if expected_session is None and reminder_revision is None:
            raise Conflict("Reload and confirm the open session.", code="stale_session")
        apply_transition(
            session,
            "finish",
            {
                "session_revision": session.revision,
                "outcome": "task_completed",
                **({"reason": data["reason"]} if "reason" in data else {}),
            },
            now,
        )
    else:
        set_task_status(task, "complete")


def progress_payload(row, account, now):
    return {
        "id": str(row.pk),
        "task_id": str(row.task_id) if row.task_id else None,
        "plan_id": str(row.block.plan_id) if row.block_id else None,
        "block_id": str(row.block.allocation_id) if row.block_id else None,
        "action": row.action,
        "recorded_at": row.recorded_at.isoformat(),
        "remaining_minutes": row.remaining_minutes,
        "reason": row.reason,
        "base_revision": account.planning_revision,
        "hints": HINTS.get(row.action, []),
        "session": session_payload(row.session, account, now) if row.session else None,
    }
