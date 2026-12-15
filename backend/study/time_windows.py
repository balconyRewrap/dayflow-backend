from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils.dateparse import parse_datetime


def day_bounds(day, timezone):
    zone = ZoneInfo(timezone)
    start = datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(
        UTC
    )
    return start, end


def parse_instant(value):
    stamp = parse_datetime(value) if isinstance(value, str) else None
    if stamp is None or stamp.utcoffset() is None:
        raise ValueError("Provide a timestamp with a UTC offset.")
    return stamp


def parse_window(data, day, timezone):
    start, end = (parse_instant(data[key]) for key in ("start", "end"))
    zone = ZoneInfo(timezone)
    for instant in (start, end):
        if instant.utcoffset() not in (
            timedelta(0),
            instant.astimezone(zone).utcoffset(),
        ):
            raise ValueError(
                "The timestamp offset does not match the date and timezone."
            )
    start, end = start.astimezone(UTC), end.astimezone(UTC)
    lower, upper = day_bounds(day, timezone)
    if not lower <= start < end <= upper:
        raise ValueError(
            "The window must have a positive duration within the selected day."
        )
    if any(instant.second or instant.microsecond for instant in (start, end)):
        raise ValueError("Use timestamps at minute boundaries.")
    return start, end


def merge(windows):
    merged = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def subtract(windows, excluded):
    result = []
    for start, end in merge(windows):
        for excluded_start, excluded_end in merge(excluded):
            if excluded_end <= start or excluded_start >= end:
                continue
            if start < excluded_start:
                result.append((start, excluded_start))
            start = max(start, excluded_end)
        if start < end:
            result.append((start, end))
    return result


def encode_windows(windows):
    return [
        {"start": start.isoformat(), "end": end.isoformat()} for start, end in windows
    ]


def decode_windows(windows):
    return [
        (parse_instant(window["start"]), parse_instant(window["end"]))
        for window in windows
    ]


def planning_window(day, timezone):
    zone = ZoneInfo(timezone)
    return tuple(
        datetime.combine(day, time(hour), tzinfo=zone).astimezone(UTC)
        for hour in (5, 23)
    )


def effective_windows(availability, day, timezone):
    lower, upper = planning_window(day, timezone)
    if availability is None:
        return [(lower, upper)]
    clipped = [
        (max(start, lower), min(end, upper))
        for start, end in decode_windows(availability.free)
        if max(start, lower) < min(end, upper)
    ]
    return subtract(clipped, decode_windows(availability.busy))
