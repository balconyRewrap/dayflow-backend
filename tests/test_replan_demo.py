from datetime import datetime

from assistant import dialogue, scheduling
from test_assistant import enable
from test_planning import DAY, PLAN, block, confirm, draft, task


def test_assistant_replan_preview_reject_confirm_and_calendar(api, monkeypatch):
    monkeypatch.setattr(
        "django.utils.timezone.now",
        lambda: datetime.fromisoformat(f"{DAY}T15:00:00+00:00"),
    )
    enable(api)
    assert (
        api.put(
            f"/api/v1/check-ins/{DAY}",
            {"energy": "low", "high_focus_minutes": 60},
            format="json",
        ).status_code
        == 200
    )
    availability_url = f"/api/v1/availability/{DAY}"
    assert (
        api.put(
            availability_url,
            {"free": [block("15:00", "23:00")], "busy": []},
            format="json",
        ).status_code
        == 200
    )
    exam = task(api, title="Colloquium", deadline="2026-05-11T12:00:00Z", load="high")
    words = task(api, title="Vocabulary", estimate_minutes=15, load="low")
    reading = task(api, title="Friday reading", estimate_minutes=30, load="medium")
    lesson = task(api, title="Fixed lesson", estimate_minutes=30, load="low")
    initial = draft(
        api,
        [
            block("15:30", "16:00", task_id=lesson, locked=True),
            block("16:00", "17:00", task_id=exam),
            block("18:45", "19:00", task_id=words),
            block("19:10", "19:40", task_id=reading),
        ],
    )
    assert initial.status_code == 201, initial.json()
    before = confirm(api, initial.json()).json()
    old = {row["task_id"]: row for row in before["blocks"]}
    availability = api.get(availability_url).json()
    calendar_url = f"/api/v1/calendar?start={DAY}&end={DAY}"
    calendar_before = api.get(calendar_url).json()

    def reply(context, repair):
        assert not repair
        assert [row["task_id"] for row in context["fixed"]] == [lesson]
        assert {row["task_id"] for row in context["movable_plan_blocks"]} == {
            exam,
            words,
            reading,
        }
        windows = [block("16:00", "17:40"), block("19:00", "23:00")]
        return dialogue.AssistantOutput(
            kind="proposal",
            message="Move colloquium prep. Keep vocabulary and leave reading unallocated.",
            changes=[
                dialogue.SuggestedChange(
                    kind="availability",
                    task_id=None,
                    fields=dialogue.ChangeFields(
                        **(
                            dict.fromkeys(dialogue.ChangeFields.model_fields)
                            | {
                                "busy": [
                                    dialogue.Window(**window) for window in windows
                                ]
                            }
                        )
                    ),
                )
            ],
            candidates=[
                scheduling.SuggestedPlan(
                    strategy="deadline_first",
                    evidence_task_id=None,
                    evidence_id=None,
                    blocks=[
                        scheduling.SuggestedBlock(
                            **block("17:40", "18:40", task_id=exam)
                        ),
                        scheduling.SuggestedBlock(
                            **block("18:45", "19:00", task_id=words)
                        ),
                    ],
                )
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", reply)

    def propose():
        response = api.post(
            "/api/v1/assistant/messages",
            {
                "date": DAY,
                "base_revision": before["base_revision"],
                "message": "I am busy from 16:00 to 17:40 and from 19:00 onward. Replan, prioritizing the exam.",
            },
            format="json",
        )
        assert response.status_code == 200, response.json()
        return response.json()["proposal"]

    proposal = propose()
    candidate = proposal["candidates"][0]
    assert candidate["diff"] == {
        "added": [],
        "removed": [old[reading]["id"]],
        "moved": [old[exam]["id"]],
    }
    assert [
        (row["task_id"], row["remaining_minutes"]) for row in candidate["unallocated"]
    ] == [
        (reading, 30),
    ]
    assert api.get(PLAN).json()["blocks"] == before["blocks"]
    assert api.get(availability_url).json() == availability
    assert api.get(calendar_url).json() == calendar_before
    rejected = api.post(f"/api/v1/proposals/{proposal['id']}/reject")
    assert rejected.status_code == 200, rejected.json()
    assert api.get(calendar_url).json() == calendar_before
    assert api.get(availability_url).json() == availability

    proposal = propose()
    accepted = confirm(api, proposal, key="replan", accept_changes=True)
    assert accepted.status_code == 200, accepted.json()
    preview = {row["id"]: row for row in proposal["candidates"][0]["blocks"]}
    calendar = api.get(calendar_url).json()["days"][0]["entries"]
    assert {row["id"] for row in calendar} == set(preview)
    for row in calendar:
        for field in ("start", "end"):
            assert datetime.fromisoformat(row[field]) == datetime.fromisoformat(
                preview[row["id"]][field]
            )
    assert old[lesson]["id"] in preview
    assert datetime.fromisoformat(
        preview[old[lesson]["id"]]["start"]
    ) == datetime.fromisoformat(old[lesson]["start"])
    assert api.get(f"/api/v1/tasks/{reading}").json()["remaining_minutes"] == 30
    assert len(api.get(availability_url).json()["busy"]) == 2
