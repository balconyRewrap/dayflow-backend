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
    assert tasks[-1]["deadline"].startswith(f"{(start + timedelta(days=364)).isoformat()}T23:59:59")
    assert all(task["title"] == "Review vocabulary" for task in tasks)
    assert all(task["remaining_minutes"] == 15 for task in tasks)


def test_daily_task_series_rejects_bad_or_past_start_date(api, account, monkeypatch):
    monkeypatch.setattr("django.utils.timezone.localdate", lambda timezone=None: date(2026, 5, 10))
    payload = {"start_date": "2026-05-09", "title": "Words", "estimate_minutes": 10}
    assert api.post("/api/v1/tasks/daily-series", payload, format="json").status_code == 400
    payload["start_date"] = "invalid"
    assert api.post("/api/v1/tasks/daily-series", payload, format="json").status_code == 400
