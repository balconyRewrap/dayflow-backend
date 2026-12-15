import uuid
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone
from execution.planning import planned_session_facts
from rest_framework.exceptions import ValidationError
from study.models import Availability, DailyCheckIn, StudyTask
from study.time_windows import effective_windows, parse_window, planning_window

from .models import PlanRevision

ELIGIBLE = (StudyTask.Status.PENDING, StudyTask.Status.IN_PROGRESS)


def minutes(start, end):
    return int((end - start).total_seconds() // 60)


@dataclass(frozen=True)
class ScheduleBlock:
    allocation_id: str
    task_id: str | None
    title: str
    load: str
    start: datetime
    end: datetime
    locked: bool = False
    fixed: bool = False

    @classmethod
    def from_record(cls, record, now):
        return cls(
            str(record.allocation_id),
            str(record.task_id) if record.task_id else None,
            record.task_title,
            record.load,
            record.start,
            record.end,
            record.locked,
            record.locked or record.start < now,
        )

    @property
    def planned_minutes(self):
        return minutes(self.start, self.end)

    def payload(self):
        return {
            "id": self.allocation_id,
            "task_id": self.task_id,
            "title": self.title,
            "kind": "study" if self.task_id else "rest",
            "load": self.load or None,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "planned_minutes": self.planned_minutes,
            "locked": self.locked,
            "fixed": self.fixed,
        }


class Snapshot:
    def __init__(self, account, day, now=None):
        self.account = account
        self.day = day
        self.now = now or timezone.now()
        self.tasks = {
            str(task.pk): task
            for task in StudyTask.objects.filter(
                Q(series_day=None) | Q(series_day=day),
                owner=account,
                status__in=ELIGIBLE,
            )
        }
        self.availability = Availability.objects.filter(owner=account, day=day).first()
        self.free = effective_windows(self.availability, day, account.timezone)
        self.check_in = DailyCheckIn.objects.filter(owner=account, day=day).first()
        self.execution = planned_session_facts(account, day, self.now)
        self.active = PlanRevision.objects.filter(
            owner=account, day=day, active=True
        ).first()
        records = list(self.active.blocks.select_related("task")) if self.active else []
        self.completed_task_ids = {
            str(block.task_id)
            for block in records
            if block.task and block.task.status == StudyTask.Status.COMPLETED
        }
        self.previous = {
            str(block.allocation_id): ScheduleBlock.from_record(block, self.now)
            for block in records
            if not (
                block.task
                and block.task.status == StudyTask.Status.ARCHIVED
                and str(block.allocation_id)
                not in self.execution.recorded_allocation_ids
            )
        }
        for key in self.execution.recorded_allocation_ids & self.previous.keys():
            self.previous[key] = replace(self.previous[key], fixed=True)


def validate_candidate(state, candidate):
    unlock = {str(value) for value in candidate.get("unlock_ids", [])}
    old = state.previous
    if any(
        key not in old
        or not old[key].locked
        or old[key].start < state.now
        or key in state.execution.recorded_allocation_ids
        for key in unlock
    ):
        raise ValidationError(
            {"unlock_ids": "Only existing future locked blocks can be unlocked."}
        )
    fixed = {
        key: block for key, block in old.items() if block.fixed and key not in unlock
    }
    blocks = list(fixed.values())
    seen = set(fixed)
    late = {str(value) for value in candidate.get("late_task_ids", [])}
    if not late <= state.tasks.keys():
        raise ValidationError({"late_task_ids": "Use eligible owned task IDs."})
    zone = ZoneInfo(state.account.timezone)
    for row in candidate.get("blocks", []):
        block_id = str(row["id"]) if row.get("id") else None
        if block_id and (block_id not in old or block_id in seen):
            raise ValidationError(
                {"blocks": "Block reference is fixed, duplicated or unknown."}
            )
        block_id = block_id or row.get("new_id") or str(uuid.uuid4())
        if block_id in seen:
            raise ValidationError({"blocks": "Block reference is duplicated."})
        seen.add(block_id)
        task_id = str(row["task_id"]) if row.get("task_id") else None
        task = state.tasks.get(task_id)
        if task_id and (task is None or task.remaining_minutes is None):
            raise ValidationError(
                {
                    "blocks": "Choose an eligible task with a confirmed remaining estimate."
                }
            )
        try:
            start, end = parse_window(row, state.day, zone.key)
        except ValueError as error:
            raise ValidationError({"blocks": str(error)}) from error
        if start < state.now:
            raise ValidationError(
                {"blocks": "New or moved blocks must start in the future."}
            )
        if (
            state.execution.open_commitment_end
            and start < state.execution.open_commitment_end
        ):
            raise ValidationError({"blocks": "Keep time for the active study session."})
        lower, upper = planning_window(state.day, zone.key)
        if not lower <= start < end <= upper:
            raise ValidationError(
                {"blocks": "Schedule between 05:00 and 23:00 local time."}
            )
        slot = getattr(state, "series_slots", {}).get(task_id)
        requested_fixed_series_slot = slot is not None and (start, end) == slot
        if not any(lower <= start < end <= upper for lower, upper in state.free):
            raise ValidationError({"blocks": "Blocks must fit confirmed free time."})
        if task and task.deadline and end > task.deadline and task_id not in late:
            raise ValidationError({"late_task_ids": "Confirm late work explicitly."})
        if slot and not requested_fixed_series_slot:
            raise ValidationError(
                {
                    "blocks": "Use the full exact time interval requested for this recurring task."
                }
            )
        blocks.append(
            ScheduleBlock(
                block_id,
                task_id,
                task.title if task else "",
                task.load if task else "",
                start,
                end,
                row.get("locked", False),
            )
        )
    blocks.sort(key=lambda block: block.start)
    _validate_timing(state, blocks)
    allocations = Counter()
    counts = Counter()
    for block in blocks:
        if (
            block.task_id is not None
            and block.end > state.now
            and block.allocation_id not in state.execution.finished_allocation_ids
        ):
            allocations[block.task_id] += minutes(
                max(block.start, state.now), block.end
            )
            counts[block.task_id] += 1
    deferred = []
    for key, task in state.tasks.items():
        remaining = task.remaining_minutes
        task_blocks = [
            block for block in blocks if block.task_id == key and not block.fixed
        ]
        if task_blocks and (
            allocations[key] > remaining or (counts[key] > 1 and not task.allow_split)
        ):
            raise ValidationError(
                {
                    "blocks": "Allocation exceeds remaining work or splitting is disabled."
                }
            )
        outstanding = (
            None if remaining is None else max(0, remaining - allocations[key])
        )
        if outstanding is None or outstanding:
            reason = candidate.get("reasons", {}).get(key)
            deferred.append(
                {
                    "task_id": key,
                    "remaining_minutes": outstanding,
                    "reason": reason
                    or (
                        "Remaining estimate required."
                        if outstanding is None
                        else "Work left unallocated."
                    ),
                }
            )
    return {
        "blocks": [block.payload() for block in blocks],
        "study_minutes": sum(
            block.planned_minutes for block in blocks if block.task_id
        ),
        "high_focus_minutes": sum(
            block.planned_minutes for block in blocks if block.load == "high"
        ),
        "unallocated": deferred,
    }


def _validate_timing(state, blocks):
    fixed_high = sum(
        b.planned_minutes * 60
        for b in blocks
        if b.fixed
        and b.load == "high"
        and b.allocation_id not in state.execution.recorded_allocation_ids
    )
    new_high = sum(
        b.planned_minutes * 60 for b in blocks if not b.fixed and b.load == "high"
    )
    total_high = (
        fixed_high
        + new_high
        + state.execution.actual_high_seconds
        + state.execution.open_high_commitment_seconds
    )
    if new_high and (
        not state.check_in or total_high > state.check_in.high_focus_minutes * 60
    ):
        raise ValidationError(
            {"blocks": "The confirmed high-focus budget is missing or exceeded."}
        )
    if any(
        b.fixed
        and b.start >= state.now
        and not any(lower <= b.start < b.end <= upper for lower, upper in state.free)
        for b in blocks
    ):
        raise ValidationError(
            {
                "blocks": "A locked block conflicts with availability. Unlock it or update the windows."
            }
        )
    previous_block = previous_study = None
    for block in blocks:
        if previous_block and block.start < previous_block.end:
            raise ValidationError({"blocks": "Blocks overlap."})
        if block.task_id:
            if (
                previous_study
                and previous_study.load == block.load == "high"
                and block.end > state.now
                and minutes(previous_study.end, block.start)
                < state.account.rest_minutes
            ):
                raise ValidationError(
                    {"blocks": "High-load sessions need a rest interval."}
                )
            previous_study = block
        previous_block = block
