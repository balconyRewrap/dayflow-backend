import uuid
from datetime import timedelta

from config.api import Conflict
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from study.services import advance_revision, lock_account
from study.time_windows import parse_instant

from .idempotency import idempotent_write
from .models import PlanBlock, PlanProposal, PlanRevision
from .risks import evaluate_risks
from .validator import Snapshot, validate_candidate


def describe_candidate(state, candidate):
    preview = validate_candidate(state, candidate)
    preview["risks"] = evaluate_risks(
        state.account,
        state.now,
        preview_day=state.day,
        preview_blocks=preview["blocks"],
        preview_tasks=state.tasks.values(),
        preview_windows=state.free,
    )
    latest = {block["id"]: block for block in preview["blocks"]}
    previous = {key: block.payload() for key, block in state.previous.items()}
    preview["diff"] = {
        "added": [key for key in latest if key not in previous],
        "removed": [key for key in previous if key not in latest],
        "moved": [
            key
            for key in latest.keys() & previous.keys()
            if (latest[key]["start"], latest[key]["end"])
            != (previous[key]["start"], previous[key]["end"])
        ],
    }
    return preview


def current_plan(state):
    plan = state.active
    data = {
        "date": state.day.isoformat(),
        "base_revision": state.account.planning_revision,
        "id": None,
        "revision": None,
        "timezone": state.account.timezone,
        "blocks": [],
    }
    if plan:
        data.update(
            id=str(plan.pk),
            revision=plan.number,
            timezone=plan.timezone,
            blocks=[row.payload() for row in state.previous.values()],
            **plan.details,
        )
        data["risks"] = evaluate_risks(state.account, state.now)
        upcoming = [
            row
            for row in state.previous.values()
            if row.end > state.now
            and row.task_id
            and row.task_id not in state.completed_task_ids
            and row.allocation_id not in state.execution.finished_allocation_ids
        ]
        data["replan_needed"] = any(
            row.task_id not in state.tasks
            or not any(
                start <= max(row.start, state.now) < row.end <= end
                for start, end in state.free
            )
            for row in upcoming
        ) or bool(
            state.check_in
            and sum(row.planned_minutes for row in upcoming if row.load == "high")
            > state.check_in.high_focus_minutes
        )
    return data


def proposal_payload(proposal, now=None):
    now = now or timezone.now()
    status = proposal.status
    if proposal.status == PlanProposal.Status.PENDING and proposal.expires_at <= now:
        status = "expired"
    return {
        "id": str(proposal.pk),
        "date": proposal.day.isoformat(),
        "timezone": proposal.timezone,
        "base_revision": proposal.base_revision,
        "status": status,
        "expires_at": proposal.expires_at.isoformat(),
        "proposed_changes": proposal.proposed_changes,
        "candidates": [entry["preview"] for entry in proposal.candidates],
    }


def check_revision(account, expected):
    if expected != account.planning_revision:
        raise Conflict(
            "Inputs changed. Refresh and prepare a new draft.", code="stale_revision"
        )


def ensure_pending(proposal, now):
    if proposal.status != PlanProposal.Status.PENDING or proposal.expires_at <= now:
        raise Conflict(
            "The draft is already closed or expired.", code="proposal_closed"
        )


def with_allocation_ids(candidate):
    return {
        **candidate,
        "blocks": [
            row
            if row.get("id") or row.get("new_id")
            else {**row, "new_id": str(uuid.uuid4())}
            for row in candidate["blocks"]
        ],
    }


def store_manual(state, candidate, proposal=None):
    candidate = with_allocation_ids(candidate)
    preview = describe_candidate(state, candidate)
    preview.update(
        id=str(uuid.uuid4()),
        strategy="manual",
    )
    data = {"input": candidate, "preview": preview}
    if proposal:
        proposal.candidates = [data]
        proposal.source = "manual"
        proposal.save(update_fields=["candidates", "source"])
        return proposal
    return PlanProposal.objects.create(
        owner=state.account,
        day=state.day,
        timezone=state.account.timezone,
        base_revision=state.account.planning_revision,
        source="manual",
        expires_at=state.now + timedelta(minutes=30),
        candidates=[data],
    )


@transaction.atomic
def create_draft(owner_id, day, candidate, key):
    account = lock_account(owner_id)

    def write():
        check_revision(account, candidate["base_revision"])
        return proposal_payload(store_manual(Snapshot(account, day), candidate))

    return idempotent_write(
        account, "create_draft", key, {"date": str(day), **candidate}, write
    )


@transaction.atomic
def edit_draft(owner_id, proposal_id, candidate):
    account = lock_account(owner_id)
    proposal = get_object_or_404(PlanProposal, pk=proposal_id, owner=account)
    state = Snapshot(account, proposal.day)
    ensure_pending(proposal, state.now)
    check_revision(account, candidate["base_revision"])
    check_revision(account, proposal.base_revision)
    if proposal.proposed_changes:
        raise ValidationError(
            {
                "proposal": "Reject or confirm the combined assistant change before editing."
            }
        )
    new_ids = {
        row["new_id"]
        for entry in proposal.candidates
        for row in entry["input"]["blocks"]
        if row.get("new_id")
    }
    for row in candidate["blocks"]:
        if row.get("id") in new_ids:
            row["new_id"] = row.pop("id")
    return proposal_payload(store_manual(state, candidate, proposal))


@transaction.atomic
def reject(owner_id, proposal_id):
    account = lock_account(owner_id)
    proposal = get_object_or_404(PlanProposal, pk=proposal_id, owner=account)
    if proposal.status == PlanProposal.Status.CONFIRMED:
        raise Conflict("The proposal has already been confirmed.")
    proposal.status = PlanProposal.Status.REJECTED
    proposal.save(update_fields=["status"])
    return proposal_payload(proposal)


def commit_plan(state, preview, source):
    account = state.account
    previous = state.active
    if previous:
        previous.active = False
        previous.save(update_fields=["active"])
    details = {
        name: preview[name]
        for name in (
            "study_minutes",
            "high_focus_minutes",
            "unallocated",
            "risks",
            "diff",
            "strategy",
            "explanation",
        )
        if name in preview
    }
    revision = PlanRevision.objects.create(
        owner=account,
        day=state.day,
        timezone=account.timezone,
        number=previous.number + 1 if previous else 1,
        source=source,
        details=details,
    )
    PlanBlock.objects.bulk_create(
        [
            PlanBlock(
                plan=revision,
                allocation_id=block["id"],
                task_id=block["task_id"],
                task_title=block["title"],
                load=block["load"] or "",
                start=parse_instant(block["start"]),
                end=parse_instant(block["end"]),
                planned_minutes=block["planned_minutes"],
                locked=block["locked"],
            )
            for block in preview["blocks"]
        ]
    )
    return revision


@transaction.atomic
def confirm(owner_id, proposal_id, data, key):
    account = lock_account(owner_id)
    proposal = get_object_or_404(PlanProposal, pk=proposal_id, owner=account)

    def write():
        state = Snapshot(account, proposal.day)
        ensure_pending(proposal, state.now)
        check_revision(account, proposal.base_revision)
        entry = next(
            (
                candidate
                for candidate in proposal.candidates
                if candidate["preview"]["id"] == data["candidate_id"]
            ),
            None,
        )
        if entry is None:
            raise ValidationError(
                {"candidate_id": "Choose a candidate from this proposal."}
            )
        candidate = entry["input"]
        if sorted(candidate.get("late_task_ids", [])) != sorted(data["late_task_ids"]):
            raise ValidationError(
                {"late_task_ids": "Explicitly accept late work from this candidate."}
            )
        if proposal.proposed_changes:
            from assistant.changes import apply_changes
            from assistant.provider import require_acknowledgment

            if proposal.source != "ai" or not data.get("accept_changes"):
                raise ValidationError(
                    {"accept_changes": "Explicitly accept the proposed changes."}
                )
            require_acknowledgment(account)
            apply_changes(state, proposal.proposed_changes, persist=True)
        if candidate.get("schedule", True):
            preview = {**entry["preview"], **describe_candidate(state, candidate)}
            commit_plan(state, preview, proposal.source)
        proposal.status = PlanProposal.Status.CONFIRMED
        proposal.save(update_fields=["status"])
        advance_revision(account)
        return current_plan(Snapshot(account, state.day, now=state.now))

    return idempotent_write(
        account, "confirm_proposal", key, {"proposal": str(proposal.pk), **data}, write
    )
