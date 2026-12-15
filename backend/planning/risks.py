from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from study.models import Availability, StudyTask
from study.time_windows import (
    day_bounds,
    effective_windows,
    merge,
    parse_instant,
    subtract,
)

from .models import PlanBlock
from .validator import ELIGIBLE, minutes


@dataclass(frozen=True)
class Allocation:
    task_id: str | None
    start: datetime
    end: datetime
    locked: bool


def evaluate_risks(
    account,
    now,
    *,
    preview_day=None,
    preview_blocks=(),
    preview_tasks=None,
    preview_windows=None,
):
    local_today = now.astimezone(ZoneInfo(account.timezone)).date()
    last_day = local_today + timedelta(days=7)
    tasks = list(
        StudyTask.objects.filter(
            owner=account,
            status__in=ELIGIBLE,
            deadline__isnull=False,
            series_day__isnull=True,
        ).order_by("deadline", "id")
    )
    saved = {
        row.day: row
        for row in Availability.objects.filter(
            owner=account, day__range=(local_today, last_day)
        )
    }
    dates = {
        day: effective_windows(saved.get(day), day, account.timezone)
        for offset in range(8)
        for day in [local_today + timedelta(days=offset)]
    }
    if preview_tasks is not None:
        tasks = sorted(
            (
                row
                for row in preview_tasks
                if row.deadline is not None and row.series_day is None
            ),
            key=lambda row: (row.deadline, str(row.pk)),
        )
    if preview_windows is not None:
        dates[preview_day] = preview_windows
    existing = PlanBlock.objects.filter(
        plan__owner=account, plan__active=True, end__gt=now
    ).exclude(task__status=StudyTask.Status.ARCHIVED)
    if preview_day is not None:
        existing = existing.exclude(plan__day=preview_day)
    scheduled = [
        Allocation(
            str(row.task_id) if row.task_id else None, row.start, row.end, row.locked
        )
        for row in existing
    ]
    scheduled.extend(
        Allocation(
            row["task_id"],
            parse_instant(row["start"]),
            parse_instant(row["end"]),
            row["locked"],
        )
        for row in preview_blocks
        if parse_instant(row["end"]) > now
    )
    fixed = [row for row in scheduled if row.locked or row.start <= now]
    results = []
    for task in tasks:
        task_id = str(task.pk)
        due = task.deadline
        payload = {
            "task_id": task_id,
            "deadline": due.isoformat(),
            "reported_missed": task.deadline_missed,
            "shortfall_minutes": None,
            "affected_task_ids": [],
        }
        relevant = [row for row in tasks if now < row.deadline <= due]
        due_day = (
            (due - timedelta(microseconds=1))
            .astimezone(ZoneInfo(account.timezone))
            .date()
        )
        if due <= now:
            status = "overdue"
        elif (
            due_day > last_day
            or not all(
                local_today + timedelta(days=offset) in dates
                for offset in range((due_day - local_today).days + 1)
            )
            or any(row.remaining_minutes is None for row in relevant)
        ):
            status = "insufficient_information"
        else:
            free = [
                (max(now, start), min(due, end))
                for windows in dates.values()
                for start, end in windows
                if max(now, start) < min(due, end)
            ]
            fixed_intervals = [
                (max(now, block.start), min(due, block.end))
                for block in fixed
                if max(now, block.start) < min(due, block.end)
            ]
            capacity = sum(minutes(a, b) for a, b in subtract(free, fixed_intervals))
            credit = defaultdict(int)
            relevant_by_id = {str(row.pk): row for row in relevant}
            for block in fixed:
                target = relevant_by_id.get(block.task_id)
                if target and block.end <= target.deadline and block.end > now:
                    credit[target.pk] += sum(
                        minutes(max(block.start, start), min(block.end, end))
                        for start, end in merge(free)
                        if max(block.start, start) < min(block.end, end)
                    )
            demand = sum(
                max(0, row.remaining_minutes - credit[row.pk]) for row in relevant
            )
            status = "no_known_time_conflict"
            if demand > capacity:
                status = "at_risk"
                payload["shortfall_minutes"] = demand - capacity
                payload["affected_task_ids"] = [str(row.pk) for row in relevant]
        if status != "overdue" and any(
            row.task_id == task_id and row.end > due for row in scheduled
        ):
            status = "at_risk"
        results.append({**payload, "status": status})
    return results


def available_minutes(state):
    start_of_day, _ = day_bounds(state.day, state.account.timezone)
    after = max(state.now, start_of_day)
    return sum(
        minutes(max(after, start), end) for start, end in state.free if end > after
    )
