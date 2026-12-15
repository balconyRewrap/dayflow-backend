from copy import copy
from datetime import datetime, time, timedelta
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from django.utils import timezone
from planning.validator import ELIGIBLE
from rest_framework.exceptions import ValidationError
from study.api import (
    AvailabilityInput,
    CheckInSerializer,
    DailyTaskSeriesInput,
    TaskSerializer,
)
from study.models import Availability, DailyCheckIn, StudyTask
from study.time_windows import (
    effective_windows,
    encode_windows,
    merge,
    parse_window,
    planning_window,
)


def apply_changes(state, changes, *, persist=False):
    for change in changes:
        kind, payload = change["kind"], change["payload"]
        if kind in {"create_task", "update_task"}:
            _task_change(state, kind, change["id"], payload, persist)
        elif kind in {"archive_task", "delete_task"}:
            _remove_task(state, kind, change["id"], persist)
        elif kind == "delete_all_tasks":
            _delete_all_tasks(state, persist)
        elif kind == "create_daily_series":
            _create_series(state, change["id"], payload, persist)
        elif kind == "check_in":
            data = CheckInSerializer(data=payload)
            data.is_valid(raise_exception=True)
            values = {"owner": state.account, "day": state.day}
            if persist:
                state.check_in, _ = DailyCheckIn.objects.update_or_create(
                    **values, defaults=data.validated_data
                )
            else:
                state.check_in = DailyCheckIn(**values, **data.validated_data)
        elif kind == "availability":
            data = AvailabilityInput(data=payload)
            data.is_valid(raise_exception=True)
            try:
                windows = {
                    key: encode_windows(
                        merge(
                            parse_window(row, state.day, state.account.timezone)
                            for row in rows
                        )
                    )
                    for key, rows in data.validated_data.items()
                }
            except ValueError as error:
                raise ValidationError({"availability": str(error)}) from error
            values = {"owner": state.account, "day": state.day}
            if "free" not in payload:
                windows["free"] = (
                    state.availability.free
                    if state.availability
                    else encode_windows(
                        [planning_window(state.day, state.account.timezone)]
                    )
                )
            if "busy" not in payload and state.availability:
                windows["busy"] = state.availability.busy
            windows["timezone"] = state.account.timezone
            if persist:
                state.availability, _ = Availability.objects.update_or_create(
                    **values, defaults=windows
                )
            else:
                state.availability = Availability(**values, **windows)
            state.free = effective_windows(
                state.availability, state.day, state.account.timezone
            )
        else:
            raise ValidationError({"changes": "Unsupported assistant action."})


def _task_change(state, kind, task_id, payload, persist):
    existing = state.tasks.get(task_id)
    if kind == "update_task":
        existing = existing or _all_owned_task(task_id, state)
        if existing.status not in ELIGIBLE:
            raise ValidationError({"changes": "Use an eligible owned task."})
        item = copy(existing)
    else:
        if existing is not None:
            raise ValidationError(
                {"changes": "The suggested new task ID is already in use."}
            )
        item = StudyTask(
            id=task_id,
            owner=state.account,
            created_at=timezone.now(),
            updated_at=timezone.now(),
        )
    clean = {key: value for key, value in payload.items() if key != "reason"}
    ser = TaskSerializer(
        instance=item if existing else None, data=clean, partial=existing is not None
    )
    ser.is_valid(raise_exception=True)
    if not existing:
        estimate = ser.validated_data["estimate_minutes"]
        item.original_estimate_minutes = estimate
        item.remaining_minutes = estimate
    for key, value in ser.validated_data.items():
        setattr(item, key, value)
    if item.status in ELIGIBLE and item.series_day in (None, state.day):
        state.tasks[task_id] = item
    if persist:
        item.save(force_insert=existing is None)


def _all_owned_task(task_id, state):
    try:
        return StudyTask.objects.get(pk=UUID(task_id), owner=state.account)
    except (StudyTask.DoesNotExist, ValueError):
        raise ValidationError(
            {"changes": "Choose an existing task owned by this account."}
        ) from None


def _remove_task(state, kind, task_id, persist):
    item = _all_owned_task(task_id, state)
    if item.status == StudyTask.Status.IN_PROGRESS:
        raise ValidationError({"changes": "An in-progress task cannot be removed."})
    if kind == "delete_task" and (
        item.planblock_set.exists()
        or item.studysession_set.exists()
        or item.progresscheckin_set.exists()
    ):
        raise ValidationError(
            {"changes": "Archive tasks with plan or session history."}
        )
    if persist:
        if kind == "delete_task":
            item.delete()
        else:
            item.status = StudyTask.Status.ARCHIVED
            item.save(update_fields=["status", "updated_at"])
    state.tasks.pop(str(task_id), None)
    _hide_removed_blocks(state, {str(task_id)})


def _delete_all_tasks(state, persist):
    """Delete unreferenced tasks and archive tasks whose history must be retained."""
    items = list(StudyTask.objects.filter(owner=state.account))
    for item in items:
        has_history = (
            item.planblock_set.exists()
            or item.studysession_set.exists()
            or item.progresscheckin_set.exists()
        )
        if persist:
            if has_history:
                item.status = StudyTask.Status.ARCHIVED
                item.save(update_fields=["status", "updated_at"])
            else:
                item.delete()
    state.tasks.clear()
    _hide_removed_blocks(state, {str(item.pk) for item in items})


def _hide_removed_blocks(state, task_ids):
    for allocation_id, block in tuple(state.previous.items()):
        if (
            block.task_id in task_ids
            and allocation_id not in state.execution.recorded_allocation_ids
        ):
            del state.previous[allocation_id]


def _create_series(state, task_id, payload, persist):
    fields = dict(payload)
    fields.pop("remaining_minutes", None)
    duration = fields.pop("duration_minutes", None)
    if duration is not None:
        fields["estimate_minutes"] = duration
    clock = fields.pop("time", fields.pop("start_time", None))
    fields.pop("frequency", None)
    fields.pop("end_date", None)
    data = DailyTaskSeriesInput(data=fields)
    data.is_valid(raise_exception=True)
    values = data.validated_data
    start = values.pop("start_date")
    weekdays = set(values.pop("weekdays", range(1, 8)))
    estimate = values.pop("estimate_minutes")
    zone = ZoneInfo(state.account.timezone)
    try:
        if start < state.now.astimezone(zone).date():
            raise ValueError
        slot = time.fromisoformat(clock) if clock else None
        if slot and (slot.tzinfo or slot.second or slot.microsecond):
            raise ValueError
        dates = [start + timedelta(days=n) for n in range(365)]
        generated = []
        for day in dates:
            if day.isoweekday() not in weekdays:
                continue
            begin = datetime.combine(day, slot or time.max, tzinfo=zone)
            deadline = begin + timedelta(minutes=estimate) if slot else begin
            if deadline.date() != day or (
                slot is not None
                and not (time(5) <= slot < time(23) and deadline.time() <= time(23))
            ):
                raise ValueError
            if slot is not None and begin < state.now:
                # A timed occurrence that cannot be planned must not become overdue work.
                continue
            item = StudyTask(
                id=UUID(task_id)
                if day == state.day
                else uuid5(UUID(task_id), day.isoformat()),
                owner=state.account,
                original_estimate_minutes=estimate,
                estimate_minutes=estimate,
                remaining_minutes=estimate,
                deadline=deadline,
                series_day=day,
                **values,
            )
            generated.append(item)
            if day == state.day:
                state.tasks[task_id] = item
                if slot:
                    state.series_slots = getattr(state, "series_slots", {})
                    state.series_slots[task_id] = (begin, deadline)
    except (ValueError, OverflowError) as error:
        raise ValidationError(
            {
                "changes": "Use a future or current date and a local interval between 05:00 and 23:00."
            }
        ) from error
    if persist:
        StudyTask.objects.bulk_create(generated)
