from datetime import date, datetime, timedelta, timezone

import pytest
from accounts.models import Account
from rest_framework.test import APIClient
from study.time_windows import parse_window


def test_task_lifecycle_and_isolation(api):
    result = api.post(
        "/api/v1/tasks",
        {"title": "Linear algebra", "estimate_minutes": 35},
        format="json",
    )
    assert result.status_code == 201
    task = result.json()
    assert task["deadline"] is None
    path = f"/api/v1/tasks/{task['id']}"
    updated = api.patch(
        path, {"estimate_minutes": 50, "remaining_minutes": 45}, format="json"
    ).json()
    assert updated["original_estimate_minutes"] == 35
    assert updated["remaining_minutes"] == 45
    assert (
        api.patch(path, {"deadline": "2026-12-03T11:00:00"}, format="json").status_code
        == 400
    )
    assert api.get(path).json()["deadline"] is None
    assert api.post(f"{path}/complete").json()["status"] == "completed"
    assert api.post(f"{path}/reopen").json()["remaining_minutes"] == 50
    assert api.post(f"{path}/archive").json()["status"] == "archived"
    assert api.get("/api/v1/tasks?status=pending").json()["count"] == 0
    other = APIClient()
    assert other.get(path).status_code == 401
    other.force_authenticate(Account.objects.create_user(email="another@example.test"))
    assert other.get(path).status_code == 404
    assert other.post(f"{path}/complete").status_code == 404


def test_availability_and_check_in_use_local_day(api):
    today = datetime.now(timezone.utc).date().isoformat()
    path = f"/api/v1/availability/{today}"
    assert api.get(path).json()["confirmed"] is False
    assert api.put(path, {"free": []}, format="json").json()["confirmed"] is True
    windows = {
        "free": [
            {"start": f"{today}T09:00:00Z", "end": f"{today}T10:00:00Z"},
            {"start": f"{today}T09:30:00Z", "end": f"{today}T11:00:00Z"},
        ],
        "busy": [{"start": f"{today}T10:00:00Z", "end": f"{today}T10:20:00Z"}],
    }
    result = api.put(path, windows, format="json")
    assert result.status_code == 200
    assert [row["start"][11:16] for row in result.json()["effective"]] == [
        "09:00",
        "10:20",
    ]
    check_in = f"/api/v1/check-ins/{today}"
    assert (
        api.put(
            check_in, {"energy": "low", "high_focus_minutes": -1}, format="json"
        ).status_code
        == 400
    )
    saved = api.put(
        check_in, {"energy": "low", "high_focus_minutes": 45}, format="json"
    )
    assert saved.status_code == 200
    assert api.get(check_in).json()["high_focus_minutes"] == 45
    too_far = (date.fromisoformat(today) + timedelta(days=8)).isoformat()
    assert (
        api.put(
            f"/api/v1/availability/{too_far}", {"free": []}, format="json"
        ).status_code
        == 400
    )


def test_dst_offsets():
    fall = parse_window(
        {"start": "2026-10-25T02:10:00+02:00", "end": "2026-10-25T02:10:00+01:00"},
        date(2026, 10, 25),
        "Europe/Berlin",
    )
    assert fall[1] - fall[0] == timedelta(hours=1)
    utc = parse_window(
        {"start": "2026-10-25T00:10:00Z", "end": "2026-10-25T01:10:00Z"},
        date(2026, 10, 25),
        "Europe/Berlin",
    )
    assert utc == fall
    with pytest.raises(ValueError, match="offset"):
        parse_window(
            {"start": "2026-03-29T02:10:00+01:00", "end": "2026-03-29T03:30:00+02:00"},
            date(2026, 3, 29),
            "Europe/Berlin",
        )
