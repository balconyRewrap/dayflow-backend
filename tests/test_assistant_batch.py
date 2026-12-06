from assistant import dialogue
from study.models import DailyCheckIn, StudyTask
from test_assistant import enable, output
from test_planning import DAY, PLAN, confirm, planning_day, task  # noqa: F401, F811


def test_assistant_confirms_series_and_multiple_actions(api, planning_day, monkeypatch):  # noqa: F811
    enable(api)
    archived = task(api, title="Old words")
    deleted = task(api, title="Duplicate words")
    updated = task(api, title="Read")

    def reply(context, repair):
        series, first, second = context["new_task_ids"][:3]

        def change(kind, key, **values):
            return dialogue.SuggestedChange(
                kind=kind,
                task_id=key,
                fields=dialogue.ChangeFields(
                    **(dict.fromkeys(dialogue.ChangeFields.model_fields) | values)
                ),
            )

        return dialogue.AssistantOutput(
            **output(series).model_dump(),
            changes=[
                change("archive_task", archived),
                change("delete_task", deleted),
                change("update_task", updated, title="Read chapter"),
                change("create_task", first, title="Review notes", estimate_minutes=15),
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
    assert StudyTask.objects.count() == 3
    assert confirm(api, proposal).status_code == 400
    result = confirm(api, proposal, accept_changes=True)
    assert result.status_code == 200, result.json()
    assert result.json()["blocks"][0]["title"] == "Words"
    assert StudyTask.objects.filter(title="Words").count() == 53
    assert StudyTask.objects.filter(pk=archived, status="archived").exists()
    assert not StudyTask.objects.filter(pk=deleted).exists()
    assert StudyTask.objects.get(pk=updated).title == "Read chapter"
    assert (
        StudyTask.objects.filter(title__in=["Review notes", "Read examples"]).count()
        == 2
    )
    assert DailyCheckIn.objects.get().high_focus_minutes == 45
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
    changes = dialogue.verify_changes(response, [str(uuid4())])
    assert changes[0]["id"]
    assert changes[0]["payload"]["remaining_minutes"] == 60


def test_change_only_proposal_marks_schedule_as_not_requested(
    api, planning_day, monkeypatch
):  # noqa: F811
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


def test_clarification_discards_unconfirmed_changes(api, planning_day, monkeypatch):  # noqa: F811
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
