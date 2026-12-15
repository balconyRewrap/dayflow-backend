import io
import json
import subprocess
import wave
from datetime import timedelta

from assistant import dialogue, provider, scheduling, transcription
from assistant.models import Conversation
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from execution.models import StudySession
from httpx import Client, MockTransport, Response
from openai import OpenAI
from planning.models import PlanProposal
from study.models import StudyTask
from test_planning import DAY, PLAN, confirm, task
from test_planning import planning_day as planning_day


def enable(api):
    assert (
        api.patch(
            "/api/v1/me", {"provider_processing_acknowledged": True}, format="json"
        ).status_code
        == 200
    )


def request_plan(api, url="/api/v1/plans/generate"):
    return api.post(
        url,
        {
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )


def output(task_id):
    return scheduling.ScheduleOutput(
        kind="proposal",
        message="Untrusted text",
        candidates=[
            scheduling.SuggestedPlan(
                strategy="balanced",
                evidence_id=None,
                evidence_task_id=None,
                blocks=[
                    scheduling.SuggestedBlock(
                        task_id=task_id,
                        start=f"{DAY}T09:00:00Z",
                        end=f"{DAY}T09:25:00Z",
                    )
                ],
            )
        ],
    )


def test_agent_schedule_repairs_foreign_reference_and_requires_confirmation(
    api, planning_day, monkeypatch
):
    item = task(api, load="high")
    assert request_plan(api).status_code == 403
    enable(api)
    calls = []

    def fake(context, repair):
        calls.append(repair)
        assert context["tasks"][0]["id"] == item
        assert "email" not in str(context)
        return output(item if repair else "00000000-0000-0000-0000-000000000001")

    monkeypatch.setattr(scheduling, "request_schedule", fake)
    response = request_plan(api)
    assert response.status_code == 200
    assert calls == [False, True]
    assert api.get(PLAN).json()["revision"] is None
    assert confirm(api, response.json()["proposal"]).status_code == 200


def test_openai_responses_adapter_sends_strict_schema_and_disables_storage(monkeypatch):
    proposed = output("task-1")
    timeouts = []

    def handle(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/responses"
        assert body["store"] is False
        assert body["text"]["format"]["strict"] is True
        return Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "model": "fixture",
                "created_at": 1,
                "status": "completed",
                "output": [
                    {
                        "id": "msg_test",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "annotations": [],
                                "text": proposed.model_dump_json(),
                            }
                        ],
                    }
                ],
            },
        )

    def get_client(feature, timeout):
        assert feature == "LLM"
        timeouts.append(timeout)
        return OpenAI(
            api_key="fixture-only", http_client=Client(transport=MockTransport(handle))
        )

    monkeypatch.setattr(provider, "get_client", get_client)
    assert scheduling.request_schedule({"schema_version": 1}) == proposed
    assert timeouts == [60]


def test_assistant_reply_uses_one_minute_provider_timeout(monkeypatch):
    from types import SimpleNamespace

    proposed = dialogue.AssistantOutput(
        kind="clarification", candidates=[], changes=[], message="Уточните время."
    )
    timeouts = []

    class Responses:
        @staticmethod
        def parse(**kwargs):
            assert kwargs["store"] is False
            return SimpleNamespace(
                output_parsed=proposed, output_text=proposed.model_dump_json()
            )

    class Client:
        responses = Responses()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def get_client(feature, timeout):
        assert feature == "LLM"
        timeouts.append(timeout)
        return Client()

    monkeypatch.setattr(provider, "get_client", get_client)
    assert dialogue.request_reply({"schema_version": 1}, repair=False) == proposed
    assert timeouts == [60]


def test_agent_schedule_exhaustion_and_stale_call_do_not_mutate(
    api, planning_day, monkeypatch
):
    enable(api)
    item = task(api, load="high")
    monkeypatch.setattr(
        scheduling, "request_schedule", lambda context, repair: output("unknown")
    )
    assert request_plan(api).status_code == 502
    assert not PlanProposal.objects.exists()

    def stale(context, repair):
        api.patch(f"/api/v1/tasks/{item}", {"remaining_minutes": 29}, format="json")
        return output(item)

    monkeypatch.setattr(scheduling, "request_schedule", stale)
    assert request_plan(api, "/api/v1/plans/replan").json()["code"] == "stale_revision"
    assert not PlanProposal.objects.exists()


def wav_upload(seconds=1):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(1)
        file.setframerate(8000)
        file.writeframes(b"\x80" * (8000 * seconds))
    return SimpleUploadedFile("voice.wav", stream.getvalue(), content_type="audio/wav")


def test_transcription_consent_validation_and_provider_failure(api, monkeypatch):
    url = "/api/v1/assistant/transcribe"
    assert api.post(url, {"audio": wav_upload()}, format="multipart").status_code == 403
    enable(api)
    assert (
        api.post(url, {"audio": wav_upload(301)}, format="multipart").status_code == 400
    )
    bad = SimpleUploadedFile("voice.wav", b"RIFFbroken", content_type="audio/wav")
    assert api.post(url, {"audio": bad}, format="multipart").status_code == 400
    monkeypatch.setattr(
        provider, "transcribe_file", lambda name, content, mime: "Read twenty pages."
    )
    assert api.post(url, {"audio": wav_upload(90)}, format="multipart").json() == {
        "transcript": "Read twenty pages."
    }

    def unavailable(*args):
        raise provider.ProviderUnavailable()

    monkeypatch.setattr(provider, "transcribe_file", unavailable)
    assert api.post(url, {"audio": wav_upload()}, format="multipart").status_code == 503


def test_transcription_probe_timeout_is_retryable(api, monkeypatch):
    enable(api)

    def timed_out(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(transcription.subprocess, "run", timed_out)
    audio = SimpleUploadedFile(
        "voice.m4a", b"\x00\x00\x00\x18ftyp", content_type="audio/mp4"
    )
    response = api.post(
        "/api/v1/assistant/transcribe", {"audio": audio}, format="multipart"
    )
    assert response.status_code == 503
    assert response.json()["retryable"] is True


def test_briefing_learning_counts_tasks_and_honors_clear(api, account, planning_day):
    today = f"/api/v1/briefing/{DAY}"
    assert api.get(today).json()["available_minutes"] == 180
    assert api.get("/api/v1/briefing/2026-05-11").json()["available_minutes"] == 18 * 60
    for index in range(3):
        item = StudyTask.objects.create(
            owner=account,
            title=f"Reading {index}",
            activity_type="reading",
            status="completed",
            completed_at=planning_day - timedelta(days=1),
            original_estimate_minutes=20,
            estimate_minutes=20,
            remaining_minutes=0,
        )
        for minutes, completed in ((10, False), (20, True)):
            StudySession.objects.create(
                owner=account,
                task=item,
                status="finished",
                source="measured",
                active_minutes=minutes,
                completed_task=completed,
                work_date=item.completed_at.date(),
                timezone="UTC",
                original_estimate_minutes=20,
                estimate_minutes=20,
                activity_type="reading",
                load="medium",
            )
    hints = api.get(today).json()["history_hints"]
    assert [(row["count"], row["median_ratio"]) for row in hints] == [(3, 1.5)]
    assert (
        api.patch("/api/v1/me", {"use_history": False}, format="json").status_code
        == 200
    )
    assert api.get(today).json()["history_hints"] == []
    assert (
        api.patch("/api/v1/me", {"use_history": True}, format="json").status_code == 200
    )
    assert api.get(today).json()["history_hints"] == hints
    assert api.post("/api/v1/history/clear").status_code == 204
    assert api.get(today).json()["history_hints"] == []


def test_retention_purge_preserves_tasks_and_recent_messages(
    api, account, planning_day
):
    task(api)
    old = Conversation.objects.create(owner=account)
    new = Conversation.objects.create(owner=account)
    Conversation.objects.filter(pk=old.pk).update(
        updated_at=planning_day - timedelta(days=31)
    )
    call_command("purge_expired")
    assert list(Conversation.objects.values_list("pk", flat=True)) == [new.pk]
    assert StudyTask.objects.filter(owner=account).count() == 1


def test_combined_assistant_proposal_confirms_task_and_plan_together(
    api, planning_day, monkeypatch
):
    enable(api)

    def fake(context, repair):
        suggested = output(context["new_task_id"])
        fields = dict.fromkeys(dialogue.ChangeFields.model_fields)
        fields.update(title="Read a chapter", estimate_minutes=30, remaining_minutes=30)
        return dialogue.AssistantOutput(
            **suggested.model_dump(),
            changes=[
                dialogue.SuggestedChange(
                    kind="create_task",
                    task_id=context["new_task_id"],
                    fields=dialogue.ChangeFields(**fields),
                )
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", fake)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "message": "Read a chapter for half an hour.",
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )
    assert response.status_code == 200
    proposal = response.json()["proposal"]
    assert not StudyTask.objects.exists()
    assert confirm(api, proposal).status_code == 400
    result = confirm(api, proposal, accept_changes=True).json()
    item = StudyTask.objects.get()
    assert result["blocks"][0]["task_id"] == str(item.pk)
    conversation = (
        f"/api/v1/assistant/conversations/{response.json()['conversation_id']}"
    )
    assert len(api.get(conversation).json()["entries"]) == 2
    assert api.delete(conversation).status_code == 204
    assert api.get(conversation).status_code == 404


def test_delete_account_requires_password_and_removes_owned_rows(api, account):
    task(api)
    wrong = {"confirm": True, "password": "wrong"}
    assert api.delete("/api/v1/me", wrong, format="json").status_code == 400
    confirm_delete = {"confirm": True, "password": "random-long-password-057!"}
    assert api.delete("/api/v1/me", confirm_delete, format="json").status_code == 204
    assert api.get("/api/v1/me").status_code == 401
    assert not StudyTask.objects.filter(owner_id=account.pk).exists()


def test_combined_proposal_rolls_back_task_if_schedule_no_longer_valid(
    api, planning_day, monkeypatch
):
    enable(api)
    monkeypatch.setattr(
        "django.utils.timezone.now", lambda: planning_day + timedelta(minutes=50)
    )

    def fake(context, repair):
        suggested = output(context["new_task_id"])
        fields = dict.fromkeys(dialogue.ChangeFields.model_fields)
        fields.update(title="Revisable task", estimate_minutes=30)
        return dialogue.AssistantOutput(
            **suggested.model_dump(),
            changes=[
                dialogue.SuggestedChange(
                    kind="create_task",
                    task_id=context["new_task_id"],
                    fields=dialogue.ChangeFields(**fields),
                )
            ],
        )

    monkeypatch.setattr(dialogue, "request_reply", fake)
    response = api.post(
        "/api/v1/assistant/messages",
        {
            "message": "Read a chapter",
            "date": DAY,
            "base_revision": api.get(PLAN).json()["base_revision"],
        },
        format="json",
    )
    assert response.status_code == 200
    proposal = response.json()["proposal"]
    monkeypatch.setattr(
        "django.utils.timezone.now", lambda: planning_day + timedelta(minutes=61)
    )
    assert confirm(api, proposal, accept_changes=True).status_code == 400
    assert not StudyTask.objects.exists()
    assert api.get(PLAN).json()["revision"] is None
