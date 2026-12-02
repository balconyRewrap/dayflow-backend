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

## Backend task tracker

Update this checklist in the same PR as the task. Each unchecked item has one status. Use **Todo** for work yet to start, **In progress** for partial work, **In review** for a PR with remaining review or CI, and **Blocked** when an external dependency prevents the next step. List the missing step or blocker on the task line. The first unfinished task whose implementation prerequisites are met is the next one to pick up.

Use **Done** and check the box when the deliverable and acceptance checks are verified and the change is accepted through the PR workflow. The completing PR may propose the checked entry so it becomes final on the default branch when the PR merges. For existing owner work, verify the deliverable and current evidence before reconciling its status, then link the relevant commit, PR or run. For each task record the verification command or scenario, actual result, and a PR/CI or development-notes link when available. Preserve outstanding live and deployment checks in the tracker until they run or the product owner approves a documented deviation.

### 0 — Repository and CI

- [ ] [B01](IMPLEMENTATION_PLAN.md#b01) Confirm the DayFlow checkout and environment — **In review**. Verified standalone checkout on `stage1-backend`, origin default `master` at `b6b4360`, and healthy PostgreSQL 17 in Compose. See [bootstrap CI](https://github.com/balconyRewrap/dayflow-backend/actions/runs/46870755228). PR acceptance pending.
- [ ] [B02](IMPLEMENTATION_PLAN.md#b02) Bootstrap Django and PostgreSQL — **In review**. Locked install, local PostgreSQL migrations, strict OpenAPI validation and 8 tests passed. See [bootstrap CI](https://github.com/balconyRewrap/dayflow-backend/actions/runs/46870755228). PR acceptance pending.
- [ ] [B03](IMPLEMENTATION_PLAN.md#b03) Set up per-commit CI and enforce the PR workflow — **Blocked** at remote protection. [Bootstrap push CI passed](https://github.com/balconyRewrap/dayflow-backend/actions/runs/46870755228). GitHub reports `master` unprotected. Need GitHub maintainer access for protection and disposable PR verification.

### 1 — Accounts and manual inputs

- [ ] [B04](IMPLEMENTATION_PLAN.md#b04) Add authentication and preferences — **In review**. PostgreSQL API, concurrent refresh, disabled-account and throttle tests passed. PR acceptance pending.
- [ ] [B05](IMPLEMENTATION_PLAN.md#b05) Add the task lifecycle — **In review**. Task CRUD, persistence and isolation tests passed on PostgreSQL. See B20 for deployment smoke.
- [ ] [B06](IMPLEMENTATION_PLAN.md#b06) Add availability and energy check-in — **In review**. Availability normalization, empty/unknown windows, check-in, DST, and stale plan input tests passed.

### 2 — Manual planning

- [ ] [B07](IMPLEMENTATION_PLAN.md#b07) Model revisions and validate schedules — **In review**. Planning cases cover timing, availability, split policy, locks and high-focus accounting of actual work.
- [ ] [B08](IMPLEMENTATION_PLAN.md#b08) Edit and confirm plan drafts — **In review**. Tests cover draft-only block IDs, stale/expired drafts, idempotent and concurrent confirmation, and rollback.
- [ ] [B09](IMPLEMENTATION_PLAN.md#b09) Calculate deadline risk — **In review**. Tests cover candidate-specific late blocks, current-plan refresh, shortfall and unknown versus overdue.

### 3 — Execution and history

- [ ] [B10](IMPLEMENTATION_PLAN.md#b10) Persist execution sessions and actual time — **In review**. PostgreSQL execution suite covers timing, pauses, concurrent starts, retry, and retrospective reports.
- [ ] [B11](IMPLEMENTATION_PLAN.md#b11) Handle progress and reminder reconciliation — **In review**. Execution suite covers stale replies, explicit outcomes, revised energy, ownership and reminder eligibility.
- [ ] [B12](IMPLEMENTATION_PLAN.md#b12) Derive learning summaries and apply history controls — **In review**. Tests verify completion samples count per task and clear excludes old history.
- [ ] [B13](IMPLEMENTATION_PLAN.md#b13) Serve the morning briefing — **In review**. Tests cover capacity and history hints, including unknown dates.

### 4 — AI and transcription

- [ ] [B14](IMPLEMENTATION_PLAN.md#b14) Build bounded LLM context and a structured adapter — **In review**. Strict DTO and context tests run with a provider substitute. Live calls tracked under B20.
- [ ] [B15](IMPLEMENTATION_PLAN.md#b15) Generate and replan verified schedules — **In review**. Tests verify repair, consent, stale results and explicit confirmation.
- [ ] [B16](IMPLEMENTATION_PLAN.md#b16) Add the planning assistant — **In review**. Combined task and schedule confirmation and owned conversation removal tested.
- [ ] [B17](IMPLEMENTATION_PLAN.md#b17) Add file transcription — **In review**. WAV parsing, acknowledgment, malformed inputs and provider-failure handling verified. Live transcript tracked under B20.

### 5 — Release verification

- [ ] [B18](IMPLEMENTATION_PLAN.md#b18) Finish privacy, retention and operational limits — **In review**. Account deletion, credentials, consent and manual fallback checks run in the full suite. Production image enforces request body limits.
- [ ] [B19](IMPLEMENTATION_PLAN.md#b19) Verify deploy and restore — **Blocked** on an authorized public HTTPS target. Local production profile, fresh migrations, deploy checks, trusted TLS readiness and isolated PostgreSQL restore passed. See [deployment guide](deploy/README.md).
- [ ] [B20](IMPLEMENTATION_PLAN.md#b20) Run the API demo and live provider checks — **In progress**. Live calls await authorized provider credentials.

## Handoff command

Stage 1 uses the `stage1-backend` topic branch. Bootstrap `e62d3db` passed GitHub push CI. Accounts and manual inputs were added in `a7fe68f`. Follow the checklist above for the integrated backend and the remaining acceptance checks. GitHub API access for opening PRs and configuring branch protection remains pending.

Once the owner authorizes continuing backend development, run this from the DayFlow checkout:

> Continue Stage 1. Complete the remaining tasks listed in README.md in accordance with IMPLEMENTATION_PLAN.md and AGENTS.md. First, review the existing implementation and its tests. Proceed in dependency order, update task statuses, and document verification results. Use standard Git branches and pull requests. Do not force-push. Stop once you reach the backend readiness gate or when all remaining tasks are blocked.

## Verification record

- B10–B11 execution review and fixes used the configured `complex_development` role, GPT-6.2 Sol with High reasoning. `DAYFLOW_DATABASE_NAME=dayflow_execution .venv/bin/pytest -q tests/test_execution.py --tb=short` passed 6 tests. The reviewer fixed reminder outcome precedence and verified migrations, Ruff and OpenAPI.
- The orchestrator verified the integrated Stage 1 slice with `DAYFLOW_DATABASE_NAME=dayflow_integration .venv/bin/pytest -q --tb=short` (39 passed), Ruff, migration drift and strict OpenAPI. Local production Compose started on PostgreSQL 17, passed `check --deploy --fail-level WARNING`, answered `/readyz` over trusted local TLS, and restored a database with 31 migration records.
