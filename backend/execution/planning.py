from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db.models import Q
from study.models import StudyTask
from study.time_windows import day_bounds

from .models import OPEN_STATUSES, StudySession
from .services import active_seconds


@dataclass(frozen=True)
class PlanningExecution:
    recorded_allocation_ids: frozenset[str]
    open_allocation_ids: frozenset[str]
    finished_allocation_ids: frozenset[str]
    actual_high_seconds: float
    open_high_commitment_seconds: float
    open_commitment_end: datetime | None


def remaining_planned_seconds(session, now):
    return (
        max(0, session.planned_minutes * 60 - active_seconds(session, now))
        if session.planned_minutes is not None
        else None
    )


def planned_session_facts(account, day, now):
    lower, upper = day_bounds(day, account.timezone)
    sessions = (
        StudySession.objects.filter(owner=account)
        .filter(
            Q(block__plan__day=day)
            | Q(source=StudySession.Source.SELF_REPORTED, work_date=day)
            | (
                Q(started_at__lt=upper)
                & (Q(ended_at__gt=lower) | Q(ended_at__isnull=True))
            )
        )
        .select_related("block__plan")
        .prefetch_related("pauses")
    )
    recorded, opened, finished = set(), set(), set()
    high_seconds = 0
    high_commitment = 0
    commitment_end = None
    for session in sessions:
        open_session = session.status in OPEN_STATUSES
        if session.block and session.block.plan.day == day:
            allocation_id = str(session.block.allocation_id)
            recorded.add(allocation_id)
            (opened if open_session else finished).add(allocation_id)
        high_load = session.load == StudyTask.Load.HIGH
        if high_load and (session.started_at is not None or session.work_date == day):
            high_seconds += active_seconds(session, now, lower, upper)
        if open_session:
            remaining = remaining_planned_seconds(session, now)
            if remaining is not None:
                until = now + timedelta(seconds=remaining)
                if lower <= now < upper and now < until:
                    commitment_end = min(upper, until)
                if high_load:
                    high_commitment = max(
                        0, (min(upper, until) - max(lower, now)).total_seconds()
                    )
    return PlanningExecution(
        frozenset(recorded),
        frozenset(opened),
        frozenset(finished - opened),
        high_seconds,
        high_commitment,
        commitment_end,
    )
