from datetime import datetime

from accounts.models import Account
from planning.models import PlanBlock, PlanRevision
from study.models import StudyTask


def test_calendar_lists_confirmed_blocks_and_dated_tasks_for_owner(api, account):
    account.timezone = "Europe/Berlin"
    account.save(update_fields=["timezone"])
    first, second = "2026-12-15", "2026-12-16"
    plan = PlanRevision.objects.create(
        owner=account, day=first, timezone=account.timezone, number=1, source="manual"
    )

    def make_task(**fields):
        return StudyTask.objects.create(
            **({"original_estimate_minutes": 30, "estimate_minutes": 30} | fields)
        )

    due = datetime.fromisoformat(f"{first}T23:30:00+00:00")
    scheduled = make_task(owner=account, title="Scheduled", deadline=due)
    PlanBlock.objects.create(
        plan=plan,
        task=scheduled,
        task_title=scheduled.title,
        start=datetime.fromisoformat(f"{first}T18:00:00+00:00"),
        end=datetime.fromisoformat(f"{first}T19:00:00+00:00"),
        planned_minutes=60,
    )
    make_task(owner=account, title="Due after local midnight", deadline=due)
    make_task(owner=account, title="Undated task")
    make_task(
        owner=account, title="Archived", deadline=due, status=StudyTask.Status.ARCHIVED
    )
    make_task(
        owner=account,
        title="Recurring",
        series_day=second,
        deadline=datetime.fromisoformat(f"{second}T08:00:00+01:00"),
        original_estimate_minutes=20,
    )
    foreign = Account.objects.create_user(
        email="calendar-other@example.com", password="sample"
    )
    make_task(owner=foreign, title="Foreign", deadline=due)

    response = api.get("/api/v1/calendar", {"start": first, "end": second})
    assert response.status_code == 200, response.json()
    data = response.json()
    assert data["timezone"] == "Europe/Berlin"
    first_day, second_day = data["days"]
    assert first_day["date"] == first
    assert [(entry["kind"], entry["title"]) for entry in first_day["entries"]] == [
        ("block", "Scheduled")
    ]
    assert {entry["title"] for entry in second_day["entries"]} == {
        "Recurring",
        "Scheduled",
        "Due after local midnight",
    }
    recurring = next(
        entry for entry in second_day["entries"] if entry["kind"] == "series"
    )
    assert recurring["start"] == f"{second}T06:40:00Z"
    assert recurring["end"] == f"{second}T07:00:00Z"


def test_calendar_requires_a_bounded_date_range(api):
    for query in (
        {},
        {"start": "2026-12-16", "end": "2026-12-15"},
        {"start": "2026-12-01", "end": "2027-02-01"},
    ):
        assert api.get("/api/v1/calendar", query).status_code == 400
