from datetime import date, datetime

from accounts.models import Account
from assistant import dialogue, scheduling
from planning.models import PlanBlock, PlanRevision
from study.models import Availability, DailyCheckIn, StudyTask
from test_assistant import enable
from test_planning import DAY, PLAN, block, confirm, task


def setup_planning_day(api, monkeypatch):
    monkeypatch.setattr(
        "django.utils.timezone.now",
        lambda: datetime.fromisoformat(f"{DAY}T08:00:00+00:00"),
    )
    api.put(
        f"/api/v1/availability/{DAY}",
        {"free": [block("09:00", "12:00")]},
        format="json",
    )
    api.put(
        f"/api/v1/check-ins/{DAY}",
        {"energy": "low", "high_focus_minutes": 60},
        format="json",
    )


def test_assistant_confirms_series_and_multiple_actions(api, account, monkeypatch):
    setup_planning_day(api, monkeypatch)
    enable(api)
    archived = task(api, title="Old words")
    deleted = task(api, title="Duplicate words")
    updated = task(api, title="Read")

    def reply(context, repair):
        assert repair is False
        series, first, second, next_series = context["new_task_ids"][:4]

        def change(kind, key, **values):
            return dialogue.SuggestedChange(
                kind=kind,
                task_id=key,
                fields=dialogue.ChangeFields(
                    **(dict.fromkeys(dialogue.ChangeFields.model_fields) | values)
                ),
            )

        return dialogue.AssistantOutput(
            kind="proposal",
            message="Предлагаю полный план дня и две серии на разные дни.",
            candidates=[
                scheduling.SuggestedPlan(
                    strategy="balanced",
                    evidence_id=None,
                    evidence_task_id=None,
                    blocks=[
                        scheduling.SuggestedBlock(
                            task_id=series,
                            start=f"{DAY}T09:00:00Z",
                            end=f"{DAY}T09:25:00Z",
                        ),
                        scheduling.SuggestedBlock(
                            task_id=first,
                            start=f"{DAY}T09:25:00Z",
                            end=f"{DAY}T09:40:00Z",
                        ),
                        scheduling.SuggestedBlock(
                            task_id=second,
                            start=f"{DAY}T09:40:00Z",
                            end=f"{DAY}T09:55:00Z",
                        ),
                    ],
                )
            ],
            changes=[
                change("archive_task", archived),
                change("delete_task", deleted),
                change("update_task", updated, title="Read chapter"),
                change(
                    "create_task",
                    first,
                    title="Review notes",
                    estimate_minutes=15,
                    deadline=DAY,
                    energy="normal",
                ),
                change(
                    "create_task", second, title="Read examples", estimate_minutes=15
                ),
                change("check_in", None, energy="normal", high_focus_minutes=45),
                change(
                    "create_daily_series",
                    series,
                    title="Words",
                    start_date=DAY,
                    weekdays=[7],
                    time="09:00",
                    duration_minutes=25,
                ),
                change(
                    "create_daily_series",
                    next_series,
                    title="Gym",
                    start_date="2026-05-11",
                    weekdays=[1],
                    time="11:00",
                    duration_minutes=30,
                ),
                change(
                    "availability",
                    None,
                    free=[
                        dialogue.Window(
                            start=f"{DAY}T09:00:00Z", end=f"{DAY}T12:00:00Z"
                        )
                    ],
                ),
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", reply)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
            "message": "Replace old vocabulary tasks, add study tasks and plan today.",
        },
        format="json",
    )
    assert response.status_code == 200, response.json()
    proposal = response.json()["proposal"]
    review_notes = next(
        row["payload"]
        for row in proposal["proposed_changes"]
        if row["payload"].get("title") == "Review notes"
    )
    assert "energy" not in review_notes
    assert review_notes["deadline"] == "2026-05-11T00:00:00+00:00"
    assert StudyTask.objects.count() == 3
    assert confirm(api, proposal).status_code == 400
    result = confirm(api, proposal, accept_changes=True)
    assert result.status_code == 200, result.json()
    assert [row["title"] for row in result.json()["blocks"]] == [
        "Words",
        "Review notes",
        "Read examples",
    ]
    assert StudyTask.objects.filter(title="Words").count() == 53
    assert StudyTask.objects.filter(title="Gym").count() == 53
    assert StudyTask.objects.filter(pk=archived, status="archived").exists()
    assert not StudyTask.objects.filter(pk=deleted).exists()
    assert StudyTask.objects.get(pk=updated).title == "Read chapter"
    assert (
        StudyTask.objects.filter(title__in=["Review notes", "Read examples"]).count()
        == 2
    )
    assert DailyCheckIn.objects.get().high_focus_minutes == 45
    assert Availability.objects.get(owner=account, day=DAY).free == [
        {"start": f"{DAY}T09:00:00+00:00", "end": f"{DAY}T12:00:00+00:00"}
    ]
    assert confirm(api, proposal, accept_changes=True).json() == result.json()


def test_series_change_accepts_missing_task_id_and_model_remaining_estimate():
    from uuid import uuid4

    action = dialogue.SuggestedChange(
        kind="create_daily_series",
        task_id=None,
        fields=dialogue.ChangeFields(
            **(
                dict.fromkeys(dialogue.ChangeFields.model_fields)
                | {
                    "title": "Words",
                    "start_date": DAY,
                    "duration_minutes": 60,
                    "remaining_minutes": 60,
                    "energy": "normal",
                }
            )
        ),
    )
    response = dialogue.AssistantOutput(
        kind="proposal",
        candidates=[],
        message="Create the series",
        changes=[action],
    )
    changes = dialogue.verify_changes(response, [str(uuid4())], timezone_name="UTC")
    assert changes[0]["id"]
    assert changes[0]["payload"]["remaining_minutes"] == 60
    assert "energy" not in changes[0]["payload"]


def test_change_only_proposal_marks_schedule_as_not_requested(api, monkeypatch):
    setup_planning_day(api, monkeypatch)
    enable(api)
    task_id = "70f8d9d3-883f-4f3d-b025-574e659f2f47"

    def reply(context, repair):
        return dialogue.AssistantOutput(
            kind="proposal",
            candidates=[],
            message="Create the task",
            changes=[
                dialogue.SuggestedChange(
                    kind="create_task",
                    task_id=task_id,
                    fields=dialogue.ChangeFields(
                        **(
                            dict.fromkeys(dialogue.ChangeFields.model_fields)
                            | {"title": "Vocabulary", "estimate_minutes": 30}
                        )
                    ),
                )
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", reply)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "message": "Create a vocabulary task",
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["proposal"]["candidates"][0]["schedule"] is False
    assert response.json()["message"] == "Create the task"


def test_assistant_can_propose_explicit_availability_when_none_is_confirmed(
    api, account, monkeypatch
):
    enable(api)
    monkeypatch.setattr(
        "django.utils.timezone.now",
        lambda: datetime.fromisoformat(f"{DAY}T08:00:00+00:00"),
    )

    def reply(context, repair):
        assert len(context["windows"]) == 1
        assert context["availability_confirmed"] is False
        return dialogue.AssistantOutput(
            kind="proposal",
            candidates=[],
            message="Предлагаю добавить указанное окно доступности.",
            changes=[
                dialogue.SuggestedChange(
                    kind="availability",
                    task_id=None,
                    fields=dialogue.ChangeFields(
                        **(
                            dict.fromkeys(dialogue.ChangeFields.model_fields)
                            | {
                                "free": [
                                    dialogue.Window(
                                        start=f"{DAY}T09:00:00Z",
                                        end=f"{DAY}T12:00:00Z",
                                    )
                                ]
                            }
                        )
                    ),
                )
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", reply)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "message": "Я свободен с 9 до 12, добавь окно доступности",
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )
    assert response.status_code == 200, response.json()
    assert not Availability.objects.filter(owner=account, day=DAY).exists()
    accepted = confirm(api, response.json()["proposal"], accept_changes=True)
    assert accepted.status_code == 200, accepted.json()
    assert Availability.objects.get(owner=account, day=DAY).free == [
        {"start": f"{DAY}T09:00:00+00:00", "end": f"{DAY}T12:00:00+00:00"}
    ]


def test_fixed_daily_series_make_a_schedule_without_general_availability(
    api, account, monkeypatch
):
    enable(api)
    now = datetime.fromisoformat(f"{DAY}T13:23:00+00:00")
    monkeypatch.setattr("django.utils.timezone.now", lambda: now)

    def reply(context, repair):
        assert len(context["windows"]) == 1
        assert context["availability_confirmed"] is False
        words, dinner, teeth = context["new_task_ids"][:3]
        series = [
            (words, "Learn words", "07:00"),
            (dinner, "Cook dinner", "19:00"),
            (teeth, "Brush teeth", "20:00"),
        ]
        return dialogue.AssistantOutput(
            kind="proposal",
            message="Предлагаю три ежедневные серии.",
            candidates=[
                scheduling.SuggestedPlan(
                    strategy="balanced",
                    blocks=[],
                    evidence_task_id=None,
                    evidence_id=None,
                )
            ],
            changes=[
                dialogue.SuggestedChange(
                    kind="create_daily_series",
                    task_id=task_id,
                    fields=dialogue.ChangeFields(
                        **(
                            dict.fromkeys(dialogue.ChangeFields.model_fields)
                            | {
                                "title": title,
                                "start_date": DAY,
                                "time": slot,
                                "duration_minutes": 60,
                            }
                        )
                    ),
                )
                for task_id, title, slot in series
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", reply)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "message": "Create daily routines: words at 7, dinner at 19, brush teeth at 20.",
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )
    assert response.status_code == 200, response.json()
    proposal = response.json()["proposal"]
    candidate = proposal["candidates"][0]
    assert candidate.get("schedule", True) is True
    assert [block["title"] for block in candidate["blocks"]] == [
        "Cook dinner",
        "Brush teeth",
    ]
    assert [row["payload"]["title"] for row in proposal["proposed_changes"]] == [
        "Learn words",
        "Cook dinner",
        "Brush teeth",
    ]
    words_id = proposal["proposed_changes"][0]["id"]
    assert all(row["task_id"] != words_id for row in candidate["risks"])
    assert all(row["task_id"] != words_id for row in candidate["unallocated"])
    result = confirm(api, proposal, accept_changes=True)
    assert result.status_code == 200, result.json()
    words = StudyTask.objects.filter(owner=account, title="Learn words")
    assert words.count() == 364
    assert not words.filter(series_day=DAY).exists()
    assert api.get("/api/v1/deadline-risks").json() == []


def test_assistant_bulk_deletes_all_owned_tasks_after_confirmation(
    api, account, monkeypatch
):
    setup_planning_day(api, monkeypatch)
    enable(api)
    other_account = Account.objects.create_user(
        email="other@example.test", password="random-long-password-057!"
    )
    for index in range(30):
        task(api, title=f"Task {index}")
    historical_id = task(api, title="Task with history")
    history_plan = PlanRevision.objects.create(
        owner=account,
        day=date.fromisoformat(DAY),
        timezone="UTC",
        number=1,
        source="manual",
    )
    PlanBlock.objects.create(
        plan=history_plan,
        task_id=historical_id,
        task_title="Task with history",
        start=datetime.fromisoformat(f"{DAY}T09:00:00+00:00"),
        end=datetime.fromisoformat(f"{DAY}T09:20:00+00:00"),
        planned_minutes=20,
    )
    foreign_task = StudyTask.objects.create(
        owner=other_account,
        title="Foreign task",
        original_estimate_minutes=20,
        estimate_minutes=20,
        remaining_minutes=20,
    )

    def reply(context, repair):
        return dialogue.AssistantOutput(
            kind="proposal",
            candidates=[],
            message="Все ваши задачи удалены.",
            changes=[
                dialogue.SuggestedChange(
                    kind="delete_all_tasks",
                    task_id=None,
                    fields=dialogue.ChangeFields(
                        **dict.fromkeys(dialogue.ChangeFields.model_fields)
                    ),
                )
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", reply)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "message": "Удали все мои задачи",
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )
    assert response.status_code == 200, response.json()
    assert "ещё не выполнено" in response.json()["message"]
    assert StudyTask.objects.filter(owner=account).count() == 31
    assert len(api.get(PLAN).json()["blocks"]) == 1
    accepted = confirm(api, response.json()["proposal"], accept_changes=True)
    assert accepted.status_code == 200, accepted.json()
    assert accepted.json()["blocks"] == []
    assert api.get(PLAN).json()["blocks"] == []
    assert api.get(f"/api/v1/briefing/{DAY}").json()["plan"]["blocks"] == []
    assert StudyTask.objects.filter(owner=account).count() == 1
    retained = StudyTask.objects.get(pk=historical_id)
    assert retained.status == StudyTask.Status.ARCHIVED
    assert retained.planblock_set.exists()
    assert StudyTask.objects.filter(pk=foreign_task.pk, owner=other_account).exists()


def test_clarification_discards_unconfirmed_changes(api, monkeypatch):
    setup_planning_day(api, monkeypatch)
    enable(api)

    def reply(context, repair):
        return dialogue.AssistantOutput(
            kind="clarification",
            candidates=[],
            message="Уточни точное время окна доступности.",
            changes=[
                dialogue.SuggestedChange(
                    kind="create_daily_series",
                    task_id=None,
                    fields=dialogue.ChangeFields(
                        **(
                            dict.fromkeys(dialogue.ChangeFields.model_fields)
                            | {
                                "title": "Words",
                                "start_date": "2026-05-11",
                                "duration_minutes": 60,
                            }
                        )
                    ),
                )
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", reply)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "message": "Change my availability and create a daily series",
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["kind"] == "clarification"
    assert response.json()["message"] == "Уточни точное время окна доступности."
    assert response.json()["proposal"] is None
    assert not StudyTask.objects.exists()
