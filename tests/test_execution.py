from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from accounts.models import Account
from django.db import close_old_connections, connection
from execution.models import ProgressCheckIn, StudySession
from execution.planning import planned_session_facts
from planning.models import PlanBlock, PlanRevision
from rest_framework.test import APIClient
from study.models import StudyTask

BASE = "/api/v1"
NOW = datetime(2026, 12, 2, 9, tzinfo=timezone.utc)


@pytest.fixture
def staff(monkeypatch, db):
    holder = [NOW]
    monkeypatch.setattr("django.utils.timezone.now", lambda: holder[0])
    owner = Account.objects.create_user(
        email="review@example.test",
        password="random-long-password-057!",
        reminders_enabled=True,
    )
    client = APIClient()
    client.force_authenticate(owner)
    task = StudyTask.objects.create(
        owner=owner,
        title="Review",
        original_estimate_minutes=90,
        estimate_minutes=75,
        remaining_minutes=75,
        load="high",
    )
    plan = PlanRevision.objects.create(
        owner=owner, day=NOW.date(), timezone="UTC", number=1, source="manual"
    )
    block = PlanBlock.objects.create(
        plan=plan,
        task=task,
        start=NOW,
        end=NOW + timedelta(minutes=30),
        planned_minutes=30,
        load="high",
    )
    return holder, owner, client, task, plan, block


def post(client, route, key, **data):
    return client.post(BASE + route, data, format="json", HTTP_IDEMPOTENCY_KEY=key)


def target(plan, block):
    return {"plan_id": str(plan.pk), "block_id": str(block.allocation_id)}


def test_measurement_pauses_completion_and_reload(staff):
    clock, owner, client, task, plan, block = staff
    start = post(client, "/sessions/start", "start", **target(plan, block))
    assert start.status_code == 201, start.data
    path = "/sessions/" + start.data["id"]
    clock[0] += timedelta(minutes=5)
    paused = post(client, path + "/pause", "pause", session_revision=1)
    assert paused.status_code == 200 and paused.data["active_minutes"] == 5, paused.data
    clock[0] += timedelta(minutes=7)
    resumed = post(client, path + "/resume", "resume", session_revision=2)
    assert resumed.status_code == 200 and resumed.data["active_minutes"] == 5, (
        resumed.data
    )
    clock[0] += timedelta(minutes=5)
    paused_again = post(client, path + "/pause", "pause2", session_revision=3)
    assert paused_again.status_code == 200, paused_again.data
    clock[0] += timedelta(minutes=3)
    finish = post(
        client,
        path + "/finish",
        "finish",
        session_revision=4,
        outcome="session_finished",
        remaining_minutes=65,
    )
    assert finish.status_code == 200, finish.data
    assert finish.data["active_minutes"] == 10 and finish.data["planned_minutes"] == 30
    assert (
        finish.data["original_estimate_minutes"] == 90
        and finish.data["estimate_minutes"] == 75
    )
    assert finish.data["ended_late"] is False
    assert (
        finish.data["completed_task"] is False
        and finish.data["remaining_minutes"] == 65
    )
    assert (
        len(finish.data["pauses"]) == 2
        and finish.data["pauses"][1]["ended_at"] == clock[0].isoformat()
    )
    exact_retry = post(
        client,
        path + "/finish",
        "finish",
        session_revision=4,
        outcome="session_finished",
        remaining_minutes=65,
    )
    assert exact_retry.status_code == 200 and exact_retry.data == finish.data
    conflicting_retry = post(
        client,
        path + "/finish",
        "finish",
        session_revision=4,
        outcome="session_finished",
        remaining_minutes=30,
    )
    assert (
        conflicting_retry.status_code == 409
        and conflicting_retry.data["code"] == "idempotency_conflict"
    )
    assert client.get(BASE + path).status_code == 200
    task.refresh_from_db()
    assert task.status == "in_progress" and task.remaining_minutes == 65
    assert StudySession.objects.count() == 1


def test_retro_rollover_and_clock(staff):
    clock, owner, client, task, plan, block = staff
    bad = post(
        client,
        "/sessions/start",
        "future",
        task_id=str(task.pk),
        occurred_at=(NOW + timedelta(minutes=3)).isoformat(),
    )
    assert bad.status_code == 400
    clock[0] = NOW.replace(hour=23, minute=55)
    started = post(client, "/sessions/start", "start", task_id=str(task.pk))
    assert started.status_code == 201, started.data
    clock[0] += timedelta(minutes=20)
    end = post(
        client,
        "/sessions/" + started.data["id"] + "/finish",
        "end",
        session_revision=1,
        outcome="incomplete",
    )
    assert end.status_code == 200 and end.data["work_date"] == NOW.date().isoformat()
    assert end.data["active_minutes"] == 20
    assert planned_session_facts(owner, NOW.date(), clock[0]).actual_high_seconds == 300
    assert (
        planned_session_facts(owner, clock[0].date(), clock[0]).actual_high_seconds
        == 900
    )
    retro = post(
        client,
        "/sessions/self-reports",
        "retro",
        **target(plan, block),
        outcome="task_completed",
        active_minutes=19,
    )
    assert retro.status_code == 201, retro.data
    assert (
        retro.data["source"] == "self_reported"
        and retro.data["started_at"] is None
        and retro.data["ended_at"] is None
    )
    assert retro.data["active_minutes"] == 19 and retro.data["completed_task"] is True


def outcome_target(client, plan, block, action):
    if action == "report":
        return "/sessions/self-reports", {**target(plan, block), "active_minutes": 17}
    started = post(client, "/sessions/start", "start", **target(plan, block))
    assert started.status_code == 201 and started.data["remaining_minutes"] == 75
    return f"/sessions/{started.data['id']}/finish", {"session_revision": 1}


@pytest.mark.parametrize("action", ["finish", "report"])
def test_unchanged_remainder_snapshots_latest_task_and_retry_preserves_new_edits(
    staff, action
):
    _, owner, client, task, plan, block = staff
    path, fields = outcome_target(client, plan, block, action)
    assert (
        client.patch(
            f"{BASE}/tasks/{task.pk}", {"remaining_minutes": 55}, format="json"
        ).status_code
        == 200
    )

    payload = {**fields, "outcome": "session_finished", "preserve_remaining": True}
    saved = post(client, path, "save", **payload)
    assert saved.status_code == (201 if action == "report" else 200), saved.data
    assert saved.data["remaining_minutes"] == 55
    task.refresh_from_db()
    assert task.remaining_minutes == 55

    assert (
        client.patch(
            f"{BASE}/tasks/{task.pk}", {"remaining_minutes": 69}, format="json"
        ).status_code
        == 200
    )
    retry = post(client, path, "save", **payload)
    assert retry.status_code == saved.status_code and retry.data == saved.data
    task.refresh_from_db()
    assert task.remaining_minutes == 69
    assert StudySession.objects.filter(owner=owner).count() == 1


@pytest.mark.parametrize("action", ["finish", "report"])
def test_preserve_remainder_is_exclusive_with_explicit_clear_and_completion(
    staff, action
):
    _, _, client, task, plan, block = staff
    path, fields = outcome_target(client, plan, block, action)
    conflict = post(
        client,
        path,
        "conflict",
        **fields,
        outcome="session_finished",
        preserve_remaining=True,
        remaining_minutes=None,
    )
    assert conflict.status_code == 400
    invalid_completion = post(
        client,
        path,
        "invalid-complete",
        **fields,
        outcome="task_completed",
        preserve_remaining=True,
    )
    assert invalid_completion.status_code == 400
    task.refresh_from_db()
    assert task.remaining_minutes == 75

    payload = {**fields, "outcome": "session_finished", "remaining_minutes": None}
    cleared = post(client, path, "clear", **payload)
    assert cleared.status_code == (201 if action == "report" else 200), cleared.data
    assert cleared.data["remaining_minutes"] is None
    task.refresh_from_db()
    assert task.remaining_minutes is None
    assert (
        post(client, path, "clear", **payload, preserve_remaining=False).data
        == cleared.data
    )


def test_old_notification_and_awaiting_feedback(staff):
    clock, owner, client, task, plan, block = staff
    clock[0] += timedelta(minutes=40)
    task.deadline = NOW + timedelta(minutes=35)
    task.save(update_fields=["deadline"])
    path = BASE + "/reminders/" + NOW.date().isoformat()
    snapshot = client.get(path)
    assert snapshot.status_code == 200, snapshot
    initial = snapshot.data["blocks"][0]
    assert initial["outcome"] == "awaiting_feedback" and initial["session_id"] is None
    assert initial["deadline_overdue"] is True and initial["reported_missed"] is False
    on_track = post(
        client,
        "/progress-check-ins",
        "ontrack",
        **target(plan, block),
        action="on_track",
        reminder_revision=snapshot.data["reminder_revision"],
    )
    assert on_track.status_code == 201, on_track.data
    assert on_track.data["hints"] == []
    retry = post(
        client,
        "/progress-check-ins",
        "ontrack",
        **target(plan, block),
        action="on_track",
        reminder_revision=snapshot.data["reminder_revision"],
    )
    assert retry.status_code == 201 and retry.data == on_track.data
    stale = post(
        client,
        "/progress-check-ins",
        "late",
        **target(plan, block),
        action="completed",
        reminder_revision=snapshot.data["reminder_revision"],
    )
    assert stale.status_code == 409, stale.data
    current = client.get(path).data
    updated = post(
        client,
        "/progress-check-ins",
        "not-started",
        **target(plan, block),
        action="not_started",
        reminder_revision=current["reminder_revision"],
    )
    assert updated.status_code == 201, updated.data
    clock[0] += timedelta(seconds=1)
    later = post(
        client,
        "/progress-check-ins",
        "later-track",
        **target(plan, block),
        action="on_track",
    )
    assert later.status_code == 201
    assert client.get(path).data["blocks"][0]["outcome"] == "not_started"
    assert StudySession.objects.count() == 0 and ProgressCheckIn.objects.count() == 3


@pytest.mark.django_db(transaction=True)
def test_independent_pg_connections_prevent_parallel_start():
    owner = Account.objects.create_user(
        email="parallel@example.test", password="random-long-password-057!"
    )
    tasks = [
        StudyTask.objects.create(
            owner=owner,
            title=f"Task {i}",
            original_estimate_minutes=10,
            estimate_minutes=10,
            remaining_minutes=10,
        )
        for i in range(2)
    ]
    barrier = Barrier(2)

    def worker(i):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(owner)
            barrier.wait(timeout=10)
            return post(
                client, "/sessions/start", f"parallel-{i}", task_id=str(tasks[i].pk)
            ).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = sorted(pool.map(worker, range(2)))
    assert result == [201, 409]
    assert StudySession.objects.count() == 1


def test_reminder_eligibility_pause_resume_and_overrun(staff):
    clock, owner, client, task, plan, block = staff
    path = BASE + "/reminders/" + NOW.date().isoformat()
    created = post(client, "/sessions/start", "start", **target(plan, block))
    assert created.status_code == 201
    url = "/sessions/" + created.data["id"]
    first = client.get(path).data
    assert first["blocks"][0]["eligible"] is True
    clock[0] += timedelta(minutes=10)
    pause = post(client, url + "/pause", "pause", session_revision=1)
    assert pause.status_code == 200
    assert client.get(path).data["blocks"][0]["eligible"] is False
    clock[0] += timedelta(minutes=10)
    resume = post(client, url + "/resume", "resume", session_revision=2)
    assert resume.status_code == 200
    current = client.get(path).data
    assert current["blocks"][0]["eligible"] is True
    assert current["blocks"][0]["cadence_anchor"] == clock[0].isoformat()
    assert (
        current["blocks"][0]["target_end"]
        == (clock[0] + timedelta(minutes=20)).isoformat()
    )
    late = post(
        client,
        "/progress-check-ins",
        "delayed",
        **target(plan, block),
        action="completed",
        reminder_revision=first["reminder_revision"],
    )
    assert late.status_code == 409 and late.data["code"] == "stale_reminder"
    clock[0] += timedelta(minutes=30)
    done = post(
        client, url + "/finish", "finish", session_revision=3, outcome="task_completed"
    )
    assert done.status_code == 200
    assert done.data["ended_late"] is True and done.data["completed_task"] is True
    final = client.get(path).data
    assert final["blocks"][0]["outcome"] == "completed"
    assert (
        final["blocks"][0]["eligible"] is False
        and final["blocks"][0]["reported_missed"] is False
    )


def test_progress_persists_change_without_replacing_the_plan(staff):
    _, owner, client, task, plan, block = staff
    extra = post(
        client,
        "/progress-check-ins",
        "extra",
        **target(plan, block),
        action="need_more_time",
        remaining_minutes=42,
    )
    assert extra.status_code == 201
    assert extra.data["hints"] == ["extend", "replan"]
    task.refresh_from_db()
    assert task.remaining_minutes == 42
    changed = post(
        client,
        "/progress-check-ins",
        "energy",
        action="energy_changed",
        check_in={"energy": "low", "high_focus_minutes": 45},
    )
    assert changed.status_code == 201
    snapshot = client.get(BASE + "/check-ins/" + NOW.date().isoformat())
    assert (
        snapshot.data["energy"] == "low" and snapshot.data["high_focus_minutes"] == 45
    )
    assert PlanRevision.objects.get(owner=owner, day=NOW.date()).pk == plan.pk

    outsider = Account.objects.create_user(email="outside@example.test")
    outsider_client = APIClient()
    outsider_client.force_authenticate(outsider)
    forbidden = post(
        outsider_client,
        "/progress-check-ins",
        "foreign",
        **target(plan, block),
        action="completed",
    )
    assert forbidden.status_code == 404
    assert (
        outsider_client.get(BASE + "/reminders/" + NOW.date().isoformat()).data[
            "blocks"
        ]
        == []
    )
