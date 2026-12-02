from copy import copy

from django.utils import timezone
from planning.validator import ELIGIBLE
from rest_framework.exceptions import ValidationError
from study.api import AvailabilityInput, CheckInSerializer, TaskSerializer
from study.models import Availability, DailyCheckIn, StudyTask
from study.time_windows import effective_windows, encode_windows, merge, parse_window


def apply_changes(state, changes, *, persist=False):
    for change in changes:
        kind, payload = change["kind"], change["payload"]
        if kind in {"create_task", "update_task"}:
            _task_change(state, kind, change["id"], payload, persist)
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
            windows["timezone"] = state.account.timezone
            if persist:
                state.availability, _ = Availability.objects.update_or_create(
                    **values, defaults=windows
                )
            else:
                state.availability = Availability(**values, **windows)
            state.free = effective_windows(state.availability)
        else:
            raise ValidationError({"changes": "Unsupported assistant action."})


def _task_change(state, kind, task_id, payload, persist):
    existing = state.tasks.get(task_id)
    if kind == "update_task":
        if existing is None:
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
    if item.status in ELIGIBLE:
        state.tasks[task_id] = item
    if persist:
        item.save(force_insert=existing is None)
