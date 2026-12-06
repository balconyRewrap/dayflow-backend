from datetime import date, timedelta

from django.utils import timezone


def test_daily_task_series_creates_one_owned_task_per_day(api, account):
    start = timezone.localdate() + timedelta(days=1)
    response = api.post(
        "/api/v1/tasks/daily-series",
        {
            "start_date": start.isoformat(),
            "title": "Review vocabulary",
            "subject": "English",
            "activity_type": "review",
            "estimate_minutes": 15,
            "load": "low",
        },
        format="json",
    )
    assert response.status_code == 201
    tasks = response.json()
    assert len(tasks) == 365
    assert tasks[0]["deadline"].startswith(f"{start.isoformat()}T23:59:59")
    assert tasks[-1]["deadline"].startswith(
        f"{(start + timedelta(days=364)).isoformat()}T23:59:59"
    )
    assert all(task["title"] == "Review vocabulary" for task in tasks)
    assert all(task["remaining_minutes"] == 15 for task in tasks)


def test_daily_task_series_rejects_bad_or_past_start_date(api, account, monkeypatch):
    monkeypatch.setattr(
        "django.utils.timezone.localdate", lambda timezone=None: date(2026, 5, 10)
    )
    payload = {"start_date": "2026-05-09", "title": "Words", "estimate_minutes": 10}
    assert (
        api.post("/api/v1/tasks/daily-series", payload, format="json").status_code
        == 400
    )
    payload["start_date"] = "invalid"
    assert (
        api.post("/api/v1/tasks/daily-series", payload, format="json").status_code
        == 400
    )


def test_daily_task_series_can_select_iso_weekdays(api, account):
    start = timezone.localdate() + timedelta(days=1)
    response = api.post(
        "/api/v1/tasks/daily-series",
        {
            "start_date": start.isoformat(),
            "weekdays": [1, 3, 7],
            "title": "Review vocabulary",
            "estimate_minutes": 15,
        },
        format="json",
    )
    assert response.status_code == 201
    tasks = response.json()
    expected_days = [
        start + timedelta(days=offset)
        for offset in range(365)
        if (start + timedelta(days=offset)).isoweekday() in {1, 3, 7}
    ]
    assert len(tasks) == len(expected_days)
    assert [task["deadline"][:10] for task in tasks] == [
        day.isoformat() for day in expected_days
    ]


def test_daily_task_series_rejects_duplicate_weekdays(api, account):
    response = api.post(
        "/api/v1/tasks/daily-series",
        {
            "start_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            "weekdays": [1, 1],
            "title": "Review vocabulary",
            "estimate_minutes": 15,
        },
        format="json",
    )
    assert response.status_code == 400
