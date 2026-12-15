# Assistant integration

Send typed text or the edited STT transcript to `POST /api/v1/assistant/messages` with the selected `date`, current `base_revision` and optional `conversation_id`. Present the returned `proposal.proposed_changes` and `proposal.candidates` for review. Each change has a `kind`, an `id` (null for daily inputs), and a `payload`. The client can render all changes from the proposal without calling individual task endpoints.

Confirm the selected candidate using `POST /api/v1/proposals/{id}/confirm`, with `candidate_id`, `accept_changes: true`, any required `late_task_ids`, and an `Idempotency-Key` header reused for retries of that confirmation. Refresh tasks, daily inputs and the plan after success. On `stale_revision`, reload and request a new proposal.

A `create_daily_series` change generates occurrences within 365 days of `start_date`. An omitted `weekdays` means daily. An ISO list such as `[1,3,7]` means Monday, Wednesday and Sunday. Optional local `time` and duration constrain the selected date's candidate and set the end deadline for each occurrence. Subsequent dates have task occurrences available for planning. Deletion is available for tasks without plan, session or check-in history. Archive tasks to preserve their history.
