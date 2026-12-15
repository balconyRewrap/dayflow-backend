from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from accounts.models import Account
from django.db import close_old_connections
from planning import services
from planning.models import PlanProposal, PlanRevision
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

DAY = "2026-05-10"
PLAN = f"/api/v1/plans/{DAY}"


@pytest.fixture
def planning_day(api, monkeypatch):
    now = datetime.fromisoformat(f"{DAY}T08:00:00+00:00")
    monkeypatch.setattr("django.utils.timezone.now", lambda: now)
    assert (
        api.put(
            f"/api/v1/availability/{DAY}",
            {"free": [block("09:00", "12:00")]},
            format="json",
        ).status_code
        == 200
    )
    assert (
        api.put(
            f"/api/v1/check-ins/{DAY}",
            {"energy": "low", "high_focus_minutes": 60},
            format="json",
        ).status_code
        == 200
    )
    return now


def block(start, end, **kwargs):
    return {"start": f"{DAY}T{start}:00Z", "end": f"{DAY}T{end}:00Z", **kwargs}


def task(api, **kwargs):
    return api.post(
        "/api/v1/tasks",
        {
            "title": "Algorithms",
            "estimate_minutes": 60,
            **kwargs,
        },
        format="json",
    ).json()["id"]


def draft(api, blocks, key="preview", **fields):
    revision = api.get(PLAN).json()["base_revision"]
    return api.post(
        f"{PLAN}/drafts",
        {"base_revision": revision, "blocks": blocks, **fields},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )


def confirm(api, proposal, key="confirm", **fields):
    return api.post(
        f"/api/v1/proposals/{proposal['id']}/confirm",
        {
            "candidate_id": proposal["candidates"][0]["id"],
            **fields,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )


def test_locked_plan_and_idempotent_confirmation(api, planning_day):
    item = task(api, load="high")
    response = draft(api, [block("09:00", "09:30", task_id=item, locked=True)])
    assert response.status_code == 201
    proposal = response.json()
    assert api.get(PLAN).json()["revision"] is None
    accepted = confirm(api, proposal)
    assert accepted.status_code == 200
    assert (
        accepted.json()["blocks"][0]["id"]
        == proposal["candidates"][0]["blocks"][0]["id"]
    )
    assert confirm(api, proposal).json() == accepted.json()
    assert confirm(api, proposal, key="second").status_code == 409
    locked = accepted.json()["blocks"][0]["id"]
    overlap = draft(api, [block("09:15", "09:45", task_id=item)], key="overlap")
    assert overlap.status_code == 400
    restored = draft(api, [block("09:45", "10:15", task_id=item)], key="restore").json()
    assert [b["fixed"] for b in restored["candidates"][0]["blocks"]] == [True, False]
    assert confirm(api, restored, key="restore").json()["blocks"][0]["id"] == locked
    assert PlanRevision.objects.filter(active=True).count() == 1


@pytest.mark.parametrize(
    ("times", "rule"),
    [
        ([("08:00", "08:30")], "confirmed free time"),
        ([("09:00", "09:45"), ("09:40", "10:25")], "budget"),
        ([("09:00", "09:20"), ("09:25", "09:45")], "rest"),
    ],
)
def test_schedule_constraints_reject_bad_manual_input(api, planning_day, times, rule):
    item = task(api, load="high", estimate_minutes=180)
    result = draft(api, [block(start, end, task_id=item) for start, end in times])
    assert result.status_code == 400
    assert rule in str(result.json())
    assert not PlanProposal.objects.exists()


def test_late_work_split_and_deadline_risk(api, planning_day):
    item = task(
        api, allow_split=False, estimate_minutes=180, deadline=f"{DAY}T10:00:00Z"
    )
    assert (
        draft(
            api,
            [
                block("09:00", "09:20", task_id=item),
                block("09:30", "09:50", task_id=item),
            ],
        ).status_code
        == 400
    )
    assert draft(api, [block("09:45", "10:15", task_id=item)]).status_code == 400
    allowed = draft(
        api, [block("09:45", "10:15", task_id=item)], late_task_ids=[item]
    ).json()
    assert confirm(api, allowed).status_code == 400
    assert confirm(api, allowed, late_task_ids=[item]).status_code == 200
    risk = api.get("/api/v1/deadline-risks").json()[0]
    assert (risk["status"], risk["shortfall_minutes"], risk["affected_task_ids"]) == (
        "at_risk",
        120,
        [item],
    )
    assert (
        api.get(f"/api/v1/tasks/{item}").json()["deadline"] == f"{DAY}T10:00:00+00:00"
    )


def test_edit_stale_expired_and_unowned_draft(api, planning_day):
    item = task(api)
    proposal = draft(api, [block("09:00", "09:20", task_id=item)]).json()
    path = f"/api/v1/proposals/{proposal['id']}"
    other = APIClient()
    other.force_authenticate(
        Account.objects.create_user(email="not-owner@example.test")
    )
    assert other.get(path).status_code == 404
    edited = api.patch(
        path,
        {
            "base_revision": proposal["base_revision"],
            "blocks": [block("10:00", "10:35", task_id=item)],
        },
        format="json",
    ).json()
    assert edited["candidates"][0]["study_minutes"] == 35
    api.put(
        f"/api/v1/check-ins/{DAY}",
        {"energy": "low", "high_focus_minutes": 10},
        format="json",
    )
    assert confirm(api, edited).json()["code"] == "stale_revision"
    assert api.post(f"{path}/reject").status_code == 200
    expiring = draft(api, [], key="expiring").json()
    PlanProposal.objects.filter(pk=expiring["id"]).update(
        expires_at=planning_day - timedelta(minutes=1)
    )
    assert confirm(api, expiring).json()["code"] == "proposal_closed"
    assert api.get(PLAN).json()["revision"] is None


def test_confirmation_rolls_back_partial_plan(api, planning_day, monkeypatch):
    proposal = draft(api, []).json()
    commit_plan = services.commit_plan

    def fail_after_writing(*args):
        commit_plan(*args)
        raise ValidationError({"plan": "Simulated failure."})

    monkeypatch.setattr(services, "commit_plan", fail_after_writing)
    assert confirm(api, proposal).status_code == 400
    assert not PlanRevision.objects.exists()
    assert PlanProposal.objects.get(pk=proposal["id"]).status == "pending"


@pytest.mark.django_db(transaction=True)
def test_concurrent_confirmation_creates_one_revision(api, account, planning_day):
    proposal = draft(api, []).json()
    start = Barrier(2)

    def send():
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(Account.objects.get(pk=account.pk))
            start.wait(timeout=5)
            return confirm(client, proposal).status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: send(), range(2))) == [200, 200]
    assert PlanRevision.objects.filter(active=True).count() == 1


def test_default_capacity_and_overdue_are_independent(api, planning_day, monkeypatch):
    item = task(api, deadline="2026-05-11T10:00:00Z")
    result = api.get("/api/v1/deadline-risks").json()[0]
    assert result["status"] == "no_known_time_conflict"
    monkeypatch.setattr(
        "django.utils.timezone.now", lambda: datetime(2026, 5, 11, 11, tzinfo=UTC)
    )
    result = api.get("/api/v1/deadline-risks").json()[0]
    assert (result["task_id"], result["status"], result["reported_missed"]) == (
        item,
        "overdue",
        False,
    )


def test_candidate_risk_uses_its_own_late_block_and_plan_risk_refreshes(
    api, planning_day, monkeypatch
):
    item = task(api, estimate_minutes=20, deadline=f"{DAY}T10:00:00Z")
    response = draft(api, [block("10:00", "10:20", task_id=item)], late_task_ids=[item])
    assert response.status_code == 201
    proposal = response.json()
    assert proposal["candidates"][0]["risks"][0]["status"] == "at_risk"
    assert (
        api.get("/api/v1/deadline-risks").json()[0]["status"]
        == "no_known_time_conflict"
    )
    assert confirm(api, proposal, late_task_ids=[item]).status_code == 200
    monkeypatch.setattr(
        "django.utils.timezone.now", lambda: planning_day + timedelta(hours=3)
    )
    assert api.get(PLAN).json()["risks"][0]["status"] == "overdue"


def test_manual_preview_can_edit_its_new_block_and_keep_allocation_id(
    api, planning_day
):
    item = task(api)
    proposal = draft(api, [block("09:00", "09:20", task_id=item)]).json()
    allocation = proposal["candidates"][0]["blocks"][0]["id"]
    response = api.patch(
        f"/api/v1/proposals/{proposal['id']}",
        {
            "base_revision": proposal["base_revision"],
            "blocks": [block("09:00", "09:30", id=allocation, task_id=item)],
        },
        format="json",
    )
    assert response.status_code == 200
    assert confirm(api, response.json()).json()["blocks"][0]["id"] == allocation


def test_replan_counts_recorded_high_load_once(api, planning_day, monkeypatch):
    item = task(api, load="high", estimate_minutes=90)
    original = draft(api, [block("09:00", "09:30", task_id=item)]).json()
    accepted = confirm(api, original).json()
    monkeypatch.setattr(
        "django.utils.timezone.now", lambda: planning_day + timedelta(hours=1)
    )
    start = api.post(
        "/api/v1/sessions/start",
        {"plan_id": accepted["id"], "block_id": accepted["blocks"][0]["id"]},
        format="json",
        HTTP_IDEMPOTENCY_KEY="start",
    )
    assert start.status_code == 201
    monkeypatch.setattr(
        "django.utils.timezone.now",
        lambda: planning_day + timedelta(hours=1, minutes=20),
    )
    finished = api.post(
        f"/api/v1/sessions/{start.json()['id']}/finish",
        {"session_revision": 1, "outcome": "session_finished", "remaining_minutes": 70},
        format="json",
        HTTP_IDEMPOTENCY_KEY="finish",
    )
    assert finished.status_code == 200
    fits = draft(api, [block("09:40", "10:20", task_id=item)], key="still-fits")
    assert fits.status_code == 201
    assert fits.json()["candidates"][0]["blocks"][0]["fixed"] is True
    assert (
        draft(api, [block("09:40", "10:21", task_id=item)], key="too-much").status_code
        == 400
    )


def test_lowering_budget_flags_current_plan_for_review(api, planning_day):
    item = task(api, load="high")
    proposal = draft(api, [block("09:00", "09:30", task_id=item)]).json()
    assert confirm(api, proposal).status_code == 200
    assert api.get(PLAN).json()["replan_needed"] is False
    revised = api.put(
        f"/api/v1/check-ins/{DAY}",
        {"energy": "low", "high_focus_minutes": 15},
        format="json",
    )
    assert revised.status_code == 200
    assert api.get(PLAN).json()["replan_needed"] is True
    assert api.post(f"/api/v1/tasks/{item}/complete").status_code == 200
    current = api.get(PLAN).json()
    assert current["replan_needed"] is False
    assert current["blocks"][0]["task_id"] == item
    assert api.get(f"/api/v1/briefing/{DAY}").json()["plan"]["replan_needed"] is False


def test_default_availability_busy_only_and_night_limit(api, monkeypatch):
    monkeypatch.setattr(
        "django.utils.timezone.now",
        lambda: datetime.fromisoformat(f"{DAY}T02:00:00+00:00"),
    )
    url = f"/api/v1/availability/{DAY}"
    default = api.get(url).json()
    assert default["effective"] == [
        {"start": f"{DAY}T05:00:00+00:00", "end": f"{DAY}T23:00:00+00:00"}
    ]
    item = task(api)
    assert draft(api, [block("05:00", "06:00", task_id=item)]).status_code == 201
    for start, end in [("04:30", "05:30"), ("22:30", "23:30")]:
        result = draft(api, [block(start, end, task_id=item)], key=start)
        assert result.status_code == 400
        assert "05:00" in str(result.json())
    saved = api.put(url, {"busy": [block("10:00", "11:00")]}, format="json")
    assert saved.status_code == 200
    assert len(saved.json()["effective"]) == 2
    assert (
        draft(api, [block("10:00", "11:00", task_id=item)], key="busy").status_code
        == 400
    )
    assert (
        draft(api, [block("11:00", "12:00", task_id=item)], key="free").status_code
        == 201
    )
