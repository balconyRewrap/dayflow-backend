# Android AI-first assistant integration

Backend contract: commit `f7d2d16` on branch `feat/daily-task-series`. Check that the backend environment runs this commit and migrations. Use the root `openapi.yaml` snapshot.

## Send a chat message

Send typed text or the edited STT transcript to `POST /api/v1/assistant/messages` with the selected `date`, current `base_revision`, and optional `conversation_id`.

```json
{
  "date": "2026-12-06",
  "base_revision": 12,
  "message": "Archive old vocabulary tasks, create a Monday and Wednesday series from 07:00 for an hour, and plan today"
}
```

Show `proposal.proposed_changes` and `proposal.candidates` for review. Changes include `create_task`, `create_daily_series`, `update_task`, `archive_task`, `delete_task`, `check_in`, and `availability`. Each proposed action has `kind`, `id`, and `payload`. ISO weekdays are 1 for Monday through 7 for Sunday. Missing `weekdays` means daily. Series start date, local time, and duration are part of the proposal. No proposed change is applied before confirmation.

## Confirm or reject

Confirm the selected option using `POST /api/v1/proposals/{proposal_id}/confirm`:

```json
{
  "candidate_id": "selected candidate preview id",
  "accept_changes": true,
  "late_task_ids": []
}
```

Include an `Idempotency-Key` header and reuse it only when retrying the same confirmation after a network failure. Refresh tasks, daily inputs, and plan after success. On `stale_revision`, reload state and request a new proposal. Use the proposal reject endpoint to decline. Do not separately apply CRUD operations already included in the proposal.

## UI and verification

Keep the conversation visible and render the proposal as a review card with every data change, schedule preview, risks, and Confirm/Reject actions. Prevent duplicate taps while submitting. On network failure, retain the proposal and allow a safe retry.

Add client/API tests for multiple tasks, a recurring series, archive/delete, check-in, reject, confirm, retries, and stale revisions. On Android verify text and voice flows against real STT/LLM, including a recording up to five minutes and transcript editing before chat submission.
