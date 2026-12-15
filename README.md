# DayFlow backend

DayFlow helps students plan study around available time, deadlines and self-reported energy. Stage 1 delivers the Django, DRF and PostgreSQL API. Android work starts after the backend readiness review and separate product-owner authorization.

Read [AGENTS.md](AGENTS.md) for the workflow, [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) for task steps and acceptance checks, and the [product](PRODUCT_SPEC.md) and [technical](TECHNICAL_SPEC.md) specifications for requirements.

## Coding agents

Start Codex or Gemini CLI from the trusted DayFlow checkout and use the handoff prompt below. Both CLIs choose a role from the shared routing rules in AGENTS.md.

| Work | Codex | Gemini CLI |
|---|---|---|
| Orchestrate | GPT-6.2 Sol, Medium | Auto |
| Routine batch | GPT-6 Luna, High | `flash` |
| Complex implementation | GPT-6.2 Sol, High | `pro` |
| Critical review | GPT-6.2 Astra, Medium | `pro` |

Use Codex `/model` to check the signed-in account's available models. Gemini CLI resolves the documented Flash and Pro aliases according to the installed version and account access. Check `/agents` for the three DayFlow roles and `/memory show` for the imported AGENTS.md. If a delegate or pinned model is unavailable, the orchestrator uses another available role or completes the task directly. If Codex cannot start with the pinned default, start the project with `codex -m <available-model>` for that session. No per-task model selection is required. [Codex subagents](https://developers.openai.com/codex/subagents/), [Codex models](https://developers.openai.com/codex/models/), [Gemini subagents](https://geminicli.com/docs/core/subagents/), [Gemini routing](https://geminicli.com/docs/cli/model-routing/).

Local verification used Codex CLI 0.173.0's strict configuration check and Gemini CLI 0.72.0's agent loader and model resolver. The Gemini resolver without account flags mapped the aliases to `gemini-3-flash-preview` and `gemini-3-pro-preview`. Live entitlement and delegation calls depend on the signed-in account and were not exercised here.

## Local backend setup

```sh
uv sync --locked
docker compose up -d --wait db
uv run --locked python backend/manage.py migrate
uv run --locked python backend/manage.py runserver
```

In another terminal, `curl --fail http://127.0.0.1:8000/readyz` checks the database connection. Run `uv run --locked pytest`, `uv run --locked ruff check .` and `uv run --locked ruff format --check .` before submitting a PR. Local defaults target the Compose database on port 55432. Override settings with exported environment variables as needed.

## Android replan demo

Start the backend with the real LLM and transcription providers configured, then run:

```sh
uv run --locked python scripts/replan_demo.py --base-url http://127.0.0.1:8000
```

Each run creates a fresh fictional account, a confirmed plan, a locked seminar and a 60-minute focus budget. Run it before 19:30 Berlin time, then sign in on Android with the printed demo credentials. Open Calendar on the printed date to show the original plan.

Open Assistant, accept external processing on the demo account, and say the printed phrase. Stop recording, check the transcript and send it. The request reserves two busy intervals, leaving 80 minutes for 105 minutes of study. Show the old and new times for the colloquium, the unchanged seminar, and any unallocated minutes. Reject the first proposal and verify the original calendar. Send the request again, accept the availability and schedule changes, and reopen Calendar on the same date to compare with the preview. The exact proposed times can vary.

The PostgreSQL regression `uv run --locked pytest -q tests/test_replan_demo.py` substitutes only the model response and verifies the preview, rejection, confirmation and calendar through the API. The full backend suite passed 66 tests. Two local smoke tests on fictional accounts verified the real LLM, an unallocated task, a moved block and a matching confirmed calendar. One used typed input, and the other used a synthetic WAV recording through the real transcription endpoint.

## Backend task tracker

Update this checklist in the same PR as the task. Each unchecked item has one status. Use **Todo** for work yet to start, **In progress** for partial work, **In review** for a PR with remaining review or CI, and **Blocked** when an external dependency prevents the next step. List the missing step or blocker on the task line. The first unfinished task whose implementation prerequisites are met is the next one to pick up.

Use **Done** and check the box when the deliverable and acceptance checks are verified and the change is accepted through the PR workflow. The completing PR may propose the checked entry so it becomes final on the default branch when the PR merges. For existing owner work, verify the deliverable and current evidence before reconciling its status, then link the relevant commit, PR or run. For each task record the verification command or scenario, actual result, and a PR/CI or development-notes link when available. Preserve outstanding live and deployment checks in the tracker until they run or the product owner approves a documented deviation.

### 0 — Repository and CI

- [x] [B01](IMPLEMENTATION_PLAN.md#b01) Confirm the DayFlow checkout and environment — **Done**. Verified standalone checkout, `master` and healthy PostgreSQL 17 in Compose. [PR #1](https://github.com/balconyRewrap/dayflow-backend/pull/1).
- [x] [B02](IMPLEMENTATION_PLAN.md#b02) Bootstrap Django and PostgreSQL — **Done**. Locked dependencies, fresh PostgreSQL migrations, strict OpenAPI validation and 8 bootstrap tests passed. [Bootstrap CI](https://github.com/balconyRewrap/dayflow-backend/actions/runs/46870755228).
- [ ] [B03](IMPLEMENTATION_PLAN.md#b03) Set up per-commit CI and enforce the PR workflow — **Blocked** at remote enforcement. Push and [PR CI passed](https://github.com/balconyRewrap/dayflow-backend/actions/runs/46875777162). GitHub still reports `master` unprotected. Need maintainer API access for branch rules and disposable PR enforcement verification.

### 1 — Accounts and manual inputs

- [x] [B04](IMPLEMENTATION_PLAN.md#b04) Add authentication and preferences — **Done**. PostgreSQL API, concurrent refresh, disabled-account and throttle tests passed in the merged Stage 1 slice.
- [x] [B05](IMPLEMENTATION_PLAN.md#b05) Add the task lifecycle — **Done**. Task CRUD and isolation tests passed. Fictional study records survived local restart and backup restore.
- Demo availability defaults to 05:00–23:00 in the account timezone. A busy-only availability update subtracts busy intervals from those hours. A supplied free list can narrow the day. New plan blocks and timed assistant series must fit the permitted hours. Backend verification: 63 tests passed.

- [ ] [B06](IMPLEMENTATION_PLAN.md#b06) Add availability and energy check-in — **In review**. Availability normalization, empty/unknown windows, check-in, DST, and stale plan input tests passed.

### 2 — Manual planning

- [x] [B07](IMPLEMENTATION_PLAN.md#b07) Model revisions and validate schedules — **Done**. Planning cases cover timing, availability, split policy, locks and high-focus accounting of actual work.
- [ ] [B08](IMPLEMENTATION_PLAN.md#b08) Edit and confirm plan drafts — **In review**. Tests cover draft-only block IDs, stale/expired drafts, idempotent and concurrent confirmation, and rollback.
- [x] [B09](IMPLEMENTATION_PLAN.md#b09) Calculate deadline risk — **Done**. Tests cover candidate-specific late blocks, current-plan refresh, shortfall and unknown versus overdue.

### 3 — Execution and history

- [x] [B10](IMPLEMENTATION_PLAN.md#b10) Persist execution sessions and actual time — **Done**. PostgreSQL execution suite covers timing, pauses, concurrent starts, retry, and retrospective reports.
- [x] [B11](IMPLEMENTATION_PLAN.md#b11) Handle progress and reminder reconciliation — **Done**. Execution suite covers stale replies, explicit outcomes, revised energy, ownership and reminder eligibility.
- [ ] [B12](IMPLEMENTATION_PLAN.md#b12) Derive learning summaries and apply history controls — **In review**. Tests verify completion samples count per task and clear excludes old history.
- [x] [B13](IMPLEMENTATION_PLAN.md#b13) Serve the morning briefing — **Done**. Tests cover capacity and history hints, including unknown dates.

### 4 — AI and transcription

- [ ] [B14](IMPLEMENTATION_PLAN.md#b14) Build bounded LLM context and a structured adapter — **In review**. Strict DTO and context tests run with a provider substitute. Live calls tracked under B20.
- [ ] [B15](IMPLEMENTATION_PLAN.md#b15) Generate and replan verified schedules — **In review**. Tests verify repair, consent, stale results and explicit confirmation. The Android demo regression covers the replan diff, rejection and confirmed calendar through the API.
- [ ] [B16](IMPLEMENTATION_PLAN.md#b16) Add the planning assistant — **In review**. Tests cover one-request multi-task planning, multiple series on different dates, fixed-time series without general availability, availability proposal and confirmation, delete-all with history retention and account isolation, and owned conversation removal. Assistant and schedule provider calls allow 60 seconds; full suite: 61 passed.
- [ ] [B17](IMPLEMENTATION_PLAN.md#b17) Add file transcription — **In review**. WAV parsing, acknowledgment, malformed inputs and provider-failure handling verified. Live transcript tracked under B20.

### 5 — Release verification

- [ ] [B18](IMPLEMENTATION_PLAN.md#b18) Finish privacy, retention and operational limits — **In review**. Account deletion, credentials, consent and manual fallback checks run in the full suite. Production image enforces request body limits.
- [ ] [B19](IMPLEMENTATION_PLAN.md#b19) Verify deploy and restore — **Blocked** on an authorized public HTTPS target. Local production profile, fresh migrations, deploy checks, trusted TLS readiness, restart and restore of fictional records passed. See [deployment guide](deploy/README.md).
- [ ] [B20](IMPLEMENTATION_PLAN.md#b20) Run the API demo and live provider checks — **Blocked** on authorized LLM/STT credentials and the follow-up PR review. The [manual API demo](docs/API_DEMO.md) passed over local HTTPS with the provider disabled, including execution and replan. Live provider scenarios remain unverified.

## Handoff command

The [Stage 1 implementation PR](https://github.com/balconyRewrap/dayflow-backend/pull/1) merged into `master` at `fdd2847`. The `stage1-verification` topic branch adds the demo, UTC round-trip fix, regressions and verification records. GitHub API access for opening its follow-up PR and configuring branch protection remains pending.

Once the owner authorizes continuing backend development, run this from the DayFlow checkout:

> Continue Stage 1. Complete the remaining tasks listed in README.md in accordance with IMPLEMENTATION_PLAN.md and AGENTS.md. First, review the existing implementation and its tests. Proceed in dependency order, update task statuses, and document verification results. Use standard Git branches and pull requests. Do not force-push. Stop once you reach the backend readiness gate or when all remaining tasks are blocked.

## Verification record

- B10–B11 execution review and fixes used the configured `complex_development` role, GPT-6.2 Sol with High reasoning. `DAYFLOW_DATABASE_NAME=dayflow_execution .venv/bin/pytest -q tests/test_execution.py --tb=short` passed 6 tests. The reviewer fixed reminder outcome precedence and verified migrations, Ruff and OpenAPI.
- The orchestrator verified the integrated Stage 1 slice with `DAYFLOW_DATABASE_NAME=dayflow_integration .venv/bin/pytest -q --tb=short` (39 passed), Ruff, migration drift and strict OpenAPI. Local production Compose started on PostgreSQL 17, passed `check --deploy --fail-level WARNING`, answered `/readyz` over trusted local TLS, and restored a database with 31 migration records.
- B20 demo artifacts used `routine_development`, GPT-6 Luna with High reasoning. The agent ran `python3 -m py_compile scripts/api_demo.py` and `python3 scripts/api_demo.py --help`. The orchestrator ran the full demo against Caddy/Gunicorn on trusted local HTTPS and verified the expected HTTP 503 with providers disabled. After an API restart, readiness recovered and a separate PostgreSQL restore contained all 4 fictional task rows. The deployed media validator accepted a synthetic M4A/AAC file via FFprobe.
- The attempted `critical_review` run used the configured GPT-6.2 Astra Medium role and stopped at its usage limit before returning findings. The orchestrator reviewed confirmation directly and added a regression proving that a schedule whose time has passed rolls back the proposed task. The final run passed 43 PostgreSQL tests, Ruff, Django checks, migration drift and strict OpenAPI. The SDK HTTP fixture verified structured output and disabled provider storage. No live LLM or STT result has been recorded.

### Android API contract follow-up

The OpenAPI 1.0.0 snapshot supplied to Android described the inherited base request
serializers for session finish, cancel, and self-reports. The endpoints already use
their action-specific serializers. The generated schema now documents those inputs
and the account deletion confirmation body. Regression tests verify the emitted
request schemas and idempotency headers.
