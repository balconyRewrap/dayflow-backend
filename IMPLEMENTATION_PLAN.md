# DayFlow backend implementation plan

**Status:** Backend implementation plan. [README.md](README.md#backend-task-tracker) tracks current progress. Stage 1 begins on the owner's implementation instruction. Stage 2 requires completed backend readiness review and separate, explicit authorization.

Scope and acceptance come from [PRODUCT_SPEC.md](PRODUCT_SPEC.md). Backend invariants come from [TECHNICAL_SPEC.md](TECHNICAL_SPEC.md). Delivery order comes from [AGENTS.md](AGENTS.md) and the product owner's latest instructions. The task IDs below are implementation work items.

## 1. Starting state and proposed stack

| Area | Observed on 2026-12-02 | Consequence |
|---|---|---|
| Workspace | Three specifications. No product code, tests, lockfile, migrations, Compose files or GitHub workflow in the DayFlow folder. | Fresh backend project. Preserve the existing specifications. |
| Git | The initial sandbox view resolved to `/home/wanderer/pyscript`. Verified GitHub default `master` at `b6b4360` with a tracked README, then attached standalone clone metadata at the DayFlow root while preserving working files. The topic branch is `stage1-backend`. The sandbox may still mask the real `.git`. | Verify the root using the authorized host view before Git writes. The public GitHub repository reported `master` unprotected during B03. |
| Backend tools | WSL 2, Python 3.12.3, uv 0.11.12 and Git 2.43.0. After Docker was started, Compose v5.1.3 became available and `docker compose ls` reached the engine with socket access granted. Direct access from the sandbox was denied. No local PostgreSQL client or standard PostgreSQL socket was found in the initial check. | Recheck Compose access in the handoff environment and start PostgreSQL in B02. Run CI on Linux with a PostgreSQL service. [Docker WSL setup](https://docs.docker.com/desktop/features/wsl/). |
| Credentials and hosting | Checked provider and database environment variable names were unset. GitHub settings, access tier, deployment host and credentials are unverified. | Deterministic work can use fakes for provider calls. Live smoke and remote readiness require authorized access. |
| Android | Node 22.22.2, npm 10.9.7 and Java 21 are present. No `adb` or `sdkmanager` on PATH, Android SDK environment variables, or SDK at the common local paths checked. Android device connectivity is unverified. | Record for Stage 2. Backend work uses API clients and sample audio. [Expo environment setup](https://docs.expo.dev/get-started/set-up-your-environment/). |

- Use Python 3.12, Django 5.2 LTS, the supported compatible DRF release, PostgreSQL 17 and Psycopg 3. Lock actual dependency releases with uv in B02. Use Simple JWT with a short-lived access token, rotating refresh token and refresh revocation. Verify the locked auth stack together in CI. Use strict Pydantic DTOs for provider replies, DRF serializers for HTTP and drf-spectacular for OpenAPI. Use pytest/pytest-django and Ruff for tests, lint and formatting. [Django 5.2](https://docs.djangoproject.com/en/5.2/releases/5.2/), [Django PostgreSQL support](https://docs.djangoproject.com/en/5.2/ref/databases/#postgresql-notes), [PostgreSQL support policy](https://www.postgresql.org/support/versioning/), [DRF requirements](https://www.django-rest-framework.org/#requirements), [Simple JWT](https://pypi.org/project/djangorestframework-simplejwt/), [uv in GitHub Actions](https://docs.astral.sh/uv/guides/integration/github/).
- Use one Django deployment and PostgreSQL. Place Django settings and routing in `backend/config/`, with domain modules `accounts`, `study` (tasks/day inputs), `planning` (proposals, schedule validation, risks and briefing), `execution` (sessions and progress) and `assistant` (conversation, provider adapters and transcription). Keep web handlers thin. Domain services own rules and transactions. Use a single planner where the LLM produces schedules and Python validates them and computes factual summaries.
- Start with OpenAI Responses Structured Outputs and configurable `gpt-6-luna` for scheduling and assistant replies. Start file transcription with configurable `gpt-transcribe`. OpenAI lists the technical spec's example `gpt-4o-mini-transcribe` as deprecated. Model access, latency, quality and cost are live-smoke checks. Record the model and configuration used for acceptance. Keep the adapters small enough to substitute an approved model or provider if the smoke fails. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses), [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna), [File transcription](https://developers.openai.com/api/docs/guides/speech-to-text).

## 2. Domain model and invariants

| Record | Stored facts and transitions |
|---|---|
| Account and preferences | Owned account with normalized unique email, password handled by Django, IANA timezone, editable rest rule, history preference, provider-processing acknowledgment and reminder settings. Signing out revokes the refresh token. Short-lived access tokens expire normally, and deleted/inactive accounts fail authentication. |
| Study task | UUID, title, optional description/subject, editable activity type (default Other), priority, load, split permission (default on), optional deadline, immutable original estimate, current confirmed estimate, nullable remaining minutes, status and explicit deadline-miss report. Pending can become in progress or completed. Explicit reopen makes work eligible again. Archive excludes a task from proposals and retains traceable history. Session completion and whole-task completion are separate actions. |
| Day availability and check-in | Owner and local date unique in each resource. Availability records keep entered free/busy windows and expose effective free time after union and subtraction. An absent date is unknown and a confirmed empty date has zero capacity. Store current energy, chosen high-load budget, optional note and timing snapshots where used by sessions/plans. Suggested budgets are 60/120/180 minutes for Low/Normal/High. The proposed default rest rule is 10 minutes and can be changed explicitly. |
| Proposal, plan and blocks | Owner-bound expiring proposal with base revision, permitted typed edits, candidate IDs, verified explanations and status. Proposal transitions from pending to confirmed, rejected or expired. A stale base produces a conflict. An account/date has one active confirmed revision, with previous revisions superseded. Preserve past/completed/locked blocks, stable allocation links and active sessions. Store task/time/load snapshots, study or rest kind, and planned minutes. |
| Session and progress event | Task, optional block, source and timestamps, pauses, explicit outcome, original/current estimate and planned-time snapshots, actual active duration, optional reported load/energy/reason. Active and paused count toward the single open session per owner. Pause/resume can repeat, and terminal states are finished, incomplete and cancelled. A retrospective report supplies approximate duration with a self-reported source. An ended block awaiting feedback has a derived unknown outcome and creates no session. |
| Assistant and learning | Bounded owner-scoped planning conversation with optional proposal link. Derive compact learning aggregates from eligible execution records on request. Record history-clear cutoff, and clear explanatory drafts/messages that could feed cleared evidence back to providers. Account deletion removes owned live data, refresh credentials and retained drafts/messages. |

- Use UTC for instants, RFC 3339 offsets at the API boundary, and IANA timezone for calendar grouping. Use half-open intervals within a local day, permitting its following midnight as an exclusive end. Test spring gaps, both offsets of repeated fall times, timezone preference changes, and actual sessions spanning dates. Confirmed plans and historical events retain their original timezone and snapshots. Persist timestamp precision for duration arithmetic and document minute conversion once.
- Use a monotonic planning revision per account for the MVP. Every write that affects planning inputs, including progress and history controls, updates it inside a transaction. Serialize these writes on a shared account row with a fixed lock order. Snapshot inputs before releasing the DB lock for a provider call. Recheck revision and revalidate against current time at confirmation. Use database uniqueness for one active plan per date, one open session and idempotency records, and service checks for temporal/business invariants. Test rollback and races with separate PostgreSQL connections.
- Generation can persist only a validated preview and bounded assistant conversation metadata/text as applicable. It has no write access to authoritative task, preference, execution or confirmed plan state. Confirm explicitly selects a candidate and its accepted change set and late-work decisions. An amended draft is revalidated and receives an updated preview before confirmation. In one transaction resolve temporary task IDs, apply approved changes, insert the revision where selected, supersede the old one and save the idempotent result. Reject, stale confirmation and failed validation preserve prior state.
- Validate ownership and allowed references, eligible tasks, day and time bounds, overlaps, free windows, rest, splitting and complete assigned/unassigned accounting. The server derives task load, totals, risk and unallocated minutes. A preserved future block consumes its fixed remaining time, an active block consumes elapsed active work and any remaining fixed commitment exactly once, and a completed block contributes its actual known high-load work. Keep elapsed unreported time unknown and conservatively reserve its previous allocation when applying the budget. Cap new flexible work if the budget is exhausted. An irreconcilable locked/active commitment produces a specific conflict for the user to resolve. Historical conflicts remain visible. Explicit late-work consent is local to the proposal and preserves the academic deadline.
- Risk uses cumulative outstanding demand per deadline against known usable capacity from now through today and the next seven local dates. Clip windows at now and each deadline, deduct busy and fixed commitments once, and credit an eligible fixed allocation to its own task once. Use confirmed remaining estimates. Missing estimates or dates can produce `insufficient_information`, and known plan conflicts can still produce `at_risk`. Return affected tasks and minutes shortfall where calculable. Use `overdue` for unfinished work past due and keep any reported missed submission and schedule deviation independently visible. Use `no_known_time_conflict` when sufficient available evidence shows no time conflict. This result is a time-fit check.

## 3. Proposed API contract

Paths below are relative to `/api/v1`. Every private query and related ID is scoped to the authenticated owner. OpenAPI describes payloads, errors, examples and state expectations alongside implementation.

| Endpoint | Contract |
|---|---|
| `POST /auth/{register,login,refresh,logout}`, `GET/PATCH/DELETE /me` | Identity, bearer lifecycle, timezone and preferences. Deletion requires explicit confirmation and recent authentication. |
| `GET/POST /tasks`, `GET/PATCH /tasks/{id}`, `POST /tasks/{id}/{complete,reopen,archive}` | Filter and page tasks, validate fields, persist states and explicit status actions. Expose original, confirmed and remaining estimates separately. |
| `GET/PUT /availability/{date}`, `GET/PUT /check-ins/{date}` | Edit daily windows within the supported planning horizon, return normalized windows and unknown/confirmed state. Confirm energy and budget and return plan inconsistency or replan hints as appropriate. |
| `GET /plans/{date}`, `POST /plans/{generate,replan}`, `POST /plans/{date}/drafts` | Read active revision and derived facts. Request an AI preview explicitly. Create a manual preview with add/move/resize/remove and future lock/unlock actions, based on the displayed revision. |
| `GET/PATCH /proposals/{id}`, `POST /proposals/{id}/{confirm,reject}` | Retrieve or amend preview, select candidate/approved edits/late-work choices, or discard. Candidate includes strategy, blocks, verified study and high-load minutes, fitted/deferred work, deadline risks, diff and grounded explanation. Up to two distinct, independently valid candidates can be shown when there is a tradeoff. Confirm returns current authoritative data, revision and reminder inputs. |
| `POST /sessions/start`, `GET /sessions/{id}`, `POST /sessions/{id}/{pause,resume,finish,cancel}`, `POST /sessions/self-reports` | Start planned or manual study, track state and pauses, and finish with task outcome and optional remaining estimate. Accept approximate retrospective reports explicitly. Return current time anchor and revision for resume/reconciliation. |
| `POST /progress-check-ins` | Accept on track, completed, need more time, not started, need a break, harder than expected and energy change, with relevant reasons, time or energy inputs. Persist explicit facts and return suggestions to rest, extend, or request replan as appropriate. Use the same execution service for completion. An on-track report does not call the LLM. Snooze and dismiss are device actions. |
| `POST /assistant/messages`, `GET/DELETE /assistant/conversations/{id}` | Bounded text and optional owned conversation ID. Respond with `clarification`, `explanation`, `proposal` or `infeasible`. Allow task and day-input drafts, schedule generation/replan and grounded explanations. Serialize combined changes as a single preview. |
| `POST /assistant/transcribe` | Authenticate and check processing acknowledgment, then accept bounded multipart audio and return transcript text. Client can edit it and later send a separate text message. Return retry information and typed fallback on failure. |
| `GET /briefing/{date}`, `GET /deadline-risks` | Read current plan if present, remaining tasks and upcoming deadlines, confirmed/unknown capacity, energy prompt, totals, short priorities, risks and supported personalized hints. Use deterministic data or confirmed proposal rationale. A GET never triggers an AI request. |
| `GET /reminders/{date}`, `POST /history/clear` | Reconciliation snapshot includes timezone, reminder preferences, plan revision, relevant block/session IDs, schedule times, active/pause/end anchors and eligibility. History clear excludes prior work from future personalization and invalidates affected drafts. Opt-out is a preference update. |

Use stable error codes and a consistent `code`, English default `message`, optional `field_errors`, `request_id` and retry guidance shape. Use 400 for invalid input, 401 for missing/invalid authentication, 404 for inaccessible IDs, 409 for stale revisions or conflicting idempotency keys, 413/415 for oversize or unsupported media, 429 for throttling, and sanitized provider errors with appropriate 5xx and retryability. Require an `Idempotency-Key` for retriable creates, confirmation and execution actions. Scope by owner and operation, bind to the normalized payload, and return the saved result for an exact retry. Use revision tokens for concurrent updates and stale reminders. Obsolete notification responses return a refreshable conflict and the new state is fetched through the relevant read endpoint.

## 4. Work packages

Use the [README checklist](README.md#backend-task-tracker) for status. Each task gives the conditions to start, implementation steps and observable verification. Run the task-specific tests first, then the common checks in §5. Record the exact test paths or node IDs and results in the PR and link the evidence in README. A task may span small, reviewable commits. The initial workflow and backend bootstrap ship together.

A dependency can support subsequent local work once its needed code and tests are verified on the branch that work uses. Remote requirements still govern merge and backend readiness. Keep the original task open while its remaining acceptance checks are pending. Implementation can continue on independent tasks when an external check is blocked.

### Phase 0 — Repository and quality foundation

#### B01

**Confirm the DayFlow checkout and environment**

**Start when** — Stage 1 authorization.

1. Run the Git root, branch, status and remote checks from the directory the owner intends to hand over. Confirm that the specs and any existing work are present and that the remote/default branch belong to DayFlow.
2. Check Docker engine access with `docker compose ls`, and note how to reach a PostgreSQL service. Check whether a maintainer can configure GitHub protections. Record unresolved setup and access in the tracker.
3. Use the verified checkout for implementation. If the current view points at a parent repository, resolve access to the intended checkout before any Git writes.

**Verify** — Capture the Git root, intended remote and default branch, existing baseline and Docker/DB results. Compare `git rev-parse --show-toplevel`, `git ls-files`, `git remote -v` and the authorized remote/default-branch read. Mark protection settings pending in B03 if GitHub access is unavailable.

#### B02

**Bootstrap Django and PostgreSQL**

**Start when** — B01.

1. Create the Django project, lock dependencies with uv and set up isolated dev, test and production settings. Configure PostgreSQL in Compose and add placeholders to the environment example.
2. Implement liveness and DB readiness endpoints with sanitized responses. Add the first pytest tests for startup, DB availability and failure without DB. Configure Ruff and record a clean-start walkthrough.
3. Prepare the implementation commit with the B03 workflow so it receives automated checks on push.

**Verify** — Run the §5 checks available for the bootstrap, including `docker compose config --quiet`, lockfile install, fresh migration and pytest. Confirm a fresh checkout can start and report DB readiness.

#### B03

**Set up per-commit CI and enforce the PR workflow**

**Start when** — B02 checks runnable locally. Remote verification also requires GitHub maintainer access.

1. Wire `backend-lint` and `backend-tests` to the §5 commands, with a PostgreSQL service and credential-free provider fixtures. Make required checks report every introduced SHA and the PR merge result.
2. On the correct GitHub repo, configure required reviews and the two checks for the confirmed default branch. Block direct default-branch pushes and force pushes as specified in §5.
3. Use disposable PRs to exercise both failing and passing paths. Record workflow links and the observed protection result.

**Verify** — Verify that a lint or test failure blocks a PR. Push two commits together with a failing older SHA and a passing tip and verify the PR stays blocked. Verify a passing PR reaches the review gate. Confirm branch rules are active before closing B03.

**Milestone M0.** Reproducible project startup and a verified PR gate. Ship B02 and B03 together in one initial commit and PR so the first implementation commit has tests and triggers CI.

### Phase 1 — Accounts and manual inputs

#### B04

**Add authentication and preferences**

**Start when** — B02 available and B03 workflow configured. Remote protection governs merging.

1. Create the account and preferences models and migrations. Validate normalized identity, IANA timezone and bounded preferences.
2. Implement public register/login/refresh routes, authenticated logout and `/me`, plus the initial OpenAPI definitions for token responses and auth errors.
3. Apply authentication defaults and auth rate limits. Document token lifetimes, refresh rotation/revocation and the handling of concurrent refresh.

**Verify** — Run API tests for duplicate and invalid registration, expiry, revoked and concurrent refresh, logout, disabled accounts, throttling, and cross-account access. Confirm the schema reflects the token payloads.

**P01, A01.**

#### B05

**Add the task lifecycle**

**Start when** — B04.

1. Create the owned task model and migration. Store original, confirmed and remaining estimates separately. Validate title, state, activity, deadline, priority, load and split permission.
2. Implement task list/detail, filtering and paging, manual create/edit, complete, reopen and archive. Make approved changes advance the planning revision once it is introduced.
3. Document field errors and task transitions in OpenAPI. Keep status updates and ownership resolution in the study service.

**Verify** — Run CRUD and lifecycle tests with two accounts, absent and invalid deadlines, immutable original estimates, exclusion of completed/archived tasks, and private nested references as those routes are introduced. Reload the persisted task through a new client and include server restart in the B20 demo.

**P01–P02, A01.**

#### B06

**Add availability and energy check-in**

**Start when** — B04.

1. Persist owner/date availability and energy check-ins. Normalize half-open free windows and subtract busy windows, recording missing dates separately from confirmed empty dates.
2. Implement date endpoints and check-in validation, including Low/Normal/High suggested budgets and the user's confirmed budget. Expose appropriate replan hints when a confirmed plan exists.
3. Document date/offset semantics and retain snapshots used by later plans and sessions.

**Verify** — Test overlap normalization, busy subtraction, date bounds, wrong offsets, both DST transitions, empty versus unknown, invalid budget and a changed low-energy budget against plan state once B08 is available.

**P03, A02, A09.**

**Milestone M1.** Two accounts can enter and reload isolated study inputs using HTTP. The source of truth for local dates and availability is tested.

### Phase 2 — Manual plan and atomic confirmation

#### B07

**Model revisions and validate schedules**

**Start when** — B05, B06.

1. Add plan/revision, block and proposal persistence with one active confirmed revision per owner/date and stable links for preserved work. Add the account planning revision and wire writes affecting the snapshot.
2. Build one deterministic validator that accepts a candidate and verified snapshot. Check owner, day, availability, overlaps, eligibility, timing, work accounting, split permission, rest and high-load budget.
3. Return typed validation errors and canonical totals, including conflicts involving fixed work and explicit late-work choices.

**Verify** — Run table-driven validator tests for past, locked and active blocks, boundary offsets, overlaps, outside windows, actual/committed budget counted once, rest boundaries, invalid task IDs, split and non-split work, unknown/excess estimates, unallocated work and late-work consent.

**P04–P05, P09, P11–P12, A02, A04, A11.**

#### B08

**Edit and confirm plan drafts**

**Start when** — B07.

1. Implement manual preview creation and edit/lock/unlock, draft reads and reject, and authoritative plan reads with provider configuration absent.
2. Implement confirmation using version checks, a transaction and an idempotency key. Verify approved payload, expiry and current time before applying a new plan and superseding the old one.
3. Return revision and status for later reminder sync, keeping prior revision and execution links intact. Standardize conflicts and retry semantics.

**Verify** — Exercise a manual draft, amend, reject and confirm via HTTP with no provider key. Test stale/expired drafts, foreign IDs, same versus changed idempotency payloads, concurrent requests using separate PostgreSQL connections and rollback on partial failure.

**P05, P09, A10–A11.**

#### B09

**Calculate deadline risk**

**Start when** — B07.

1. Implement cumulative demand versus verified usable capacity, clipping windows and crediting fixed allocations once. Return affected tasks and verified shortfall where calculable.
2. Expose deadline risk through the API and use the same result for candidate risk. Keep schedule deviation, overdue and reported missed submission distinct.

**Verify** — Check known shortfall and unknown capacity with fixtures of comparable demand. Test deadlines inside/outside the horizon, elapsed/busy intervals, fixed and partial allocations, missing estimates/deadlines, late-work consent and overdue versus explicit missed status.

**P11–P12, A04, A07.**

**Milestone M2.** An API user can make a plan manually, reject or confirm a revision, and see verified risks. This flow remains available during provider failure.

### Phase 3 — Execution, history and reminders

#### B10

**Persist execution sessions and actual time**

**Start when** — B08.

1. Add owned sessions, pause/event data and original/current/planned snapshots. Add database protection for one open session per owner.
2. Implement start/pause/resume/finish/cancel and retrospective report. Calculate active time from persisted timing, document clock tolerance and preserve timing provenance. Update task outcome only as explicitly reported.
3. Return reloadable execution state and advance revision after accepted changes; support retry through the existing idempotency contract.

**Verify** — Run HTTP and PostgreSQL tests for repeated pauses, paused finish, early finish, overrun, day rollover, clock errors, retrospective reports, restart/reload, idempotent finish, concurrent starts, and session completion leaving the task open.

**P07, P09, A05–A07.**

#### B11

**Handle progress and reminder reconciliation**

**Start when** — B10, B09.

1. Persist explicit progress actions and reuse existing execution/check-in services for completion or energy changes. Return a replan/extend/rest hint when appropriate.
2. Expose reminder inputs with revision, block/session IDs, timing anchors and eligibility. Reject obsolete notification writes and deduplicate exact retries.
3. Derive an unknown outcome for elapsed blocks awaiting a reply. Keep the separate late/overdue facts available.

**Verify** — Test on-track with zero LLM calls, no-response with no actuals, explicit not-started, need-more-time, energy change, duplicate/stale reminders and current reminder eligibility after pause, finish or a plan revision.

**P07–P09, P12, A05–A07, A09.**

#### B12

**Derive learning summaries and apply history controls**

**Start when** — B10, B04.

1. Aggregate comparable completed tasks once per task, with source provenance and separate medians where timing sources differ. Start with the proposed 30-day window and three valid samples per usable group.
2. Emit bounded evidence references and permit adjustment suggestions against the immutable original estimate. Exclude incomplete, uncertain and untrusted durations.
3. Implement opt-out and clear, invalidate affected drafts and prevent prior learning evidence from returning through subsequent context.

**Verify** — Test window boundaries, sample eligibility, deduplication, sparse and mixed samples, ratio/median, refreshed history after progress, opt-out and clear, and repeated replan without estimate inflation.

**P10, P14, A08.**

#### B13

**Serve the morning briefing**

**Start when** — B09, B11, B12.

1. Compose read-only briefing from current plan, tasks, verified availability, check-in, risks and grounded personal hints.
2. Expose editable reminder time, enabled state and cadence through preferences. Use the existing generation action for a user-requested refresh once it is available.

**Verify** — Test no inputs, missing windows versus zero minutes, confirmed plan, next deadlines, reviewing then updating energy, disabled reminders and hints with/without evidence. Assert GET makes zero LLM calls.

**P03, P08, P12–P14, A09.**

**Milestone M3.** Manual API demo covers capture, confirm, execute, report and reload. History, risk and reminder payloads are independently testable.

### Phase 4 — Scheduling, assistant and transcription

#### B14

**Build bounded LLM context and a structured adapter**

**Start when** — B08, B09, B11, B12.

1. Define versioned strict DTOs and a context builder using server-owned inputs, constraints, fixed work, valid progress, verified risks, bounded conversation and permitted learning evidence.
2. Implement the configurable Responses adapter with provider acknowledgment, explicit deadlines and bounded retries. Handle missing material input, refusal, truncation and provider failures.
3. Keep core verification behind the adapter boundary so normal CI can exercise the entire parsing and validation pipeline with fixtures.

**Verify** — Test owner and reference bounds, missing inputs, unknown/extra fields, inert user instructions, refusals, truncation, timeout/rate limit behavior and context/data minimization. Confirm that failure preserves domain state.

**P04, P06, P09–P10, P14, A02–A03, A08, A10.**

#### B15

**Generate and replan verified schedules**

**Start when** — B14.

1. Implement generate and replan endpoints using one bounded provider call flow and shared validation. Preserve fixed/past/active work and generate an updated diff for flexible work.
2. Validate every candidate independently, add verified totals, fitted/deferred work and risks, and expose at most two meaningful valid alternatives or a specific infeasibility result.
3. Use server evidence for important explanation claims. Persist only validated previews and recheck revision before confirmation.

**Verify** — Test low energy, over-budget/rest violations, honest infeasibility, bounded repair exhaustion, stale in-flight revisions, preservation of fixed blocks, grounded rationale and declining estimate changes. Exercise real quality in B20.

**P04–P05, P09–P12, P14, A02, A04, A06, A08, A10–A11.**

#### B16

**Add the planning assistant**

**Start when** — B15.

1. Implement bounded owned conversations with read/clear operations and typed assistant replies for clarification, explanation, proposal and infeasibility.
2. Allow only approved draft operations. Validate provisional task and day-input changes in memory, then produce a combined preview where appropriate.
3. Resolve temporary references and apply approved changes through B08 confirmation. Apply conversation retention and history-control behavior.

**Verify** — Test ambiguity, follow-up context, unsupported operations, nested ownership, clear/deleted accounts, rejection without domain mutations, and rollback of a combined confirmation. Verify typed input through the public message route. Cover explicit availability changes when windows are absent or confirmed empty; include user-timed recurring tasks as exact fixed blocks even without general availability, and never place movable work outside confirmed windows. Convert empty schedule candidates to change-only proposals. Cover bulk deletion of owned tasks beyond the single-action limit and preserve task history by archiving affected tasks. Assistant and schedule LLM calls use a 60-second per-call timeout, with provider automatic retries disabled.

**P02–P06, P09, A03, A10–A11.**

#### B17

**Add file transcription**

**Start when** — B04. Verify the transcript-to-assistant path after B16.

1. Implement the transcription adapter and authenticated, acknowledgment-aware multipart endpoint. Use M4A/AAC and WAV with the proposed 60 s and 5 MiB limits.
2. Validate the body at ingress and app, check content/container/codec/duration with a bounded probe, and close/unlink temporary files across success and failures.
3. Return transcript text and sanitized retry information. Keep edited transcript submission on the independent assistant text route.

**Verify** — Test unsupported and corrupted media, excessive size/duration, empty speech, duplicate request behavior, provider failure, temporary file cleanup and edited text submission once B16 is available. Run real audio verification in B20.

**P06, A03, A10.**

**Milestone M4.** Main API flow is deterministic under fakes and uses configurable real services in smoke mode. The server retains manual functionality in outage cases.

### Phase 5 — Release verification and handoff

#### B18

**Finish privacy, retention and operational limits**

**Start when** — B13, B14–B17.

1. Complete account deletion, processing acknowledgment and retention cleanup for owned data, expired drafts, conversation and learning controls.
2. Review owner scoping of every protected API, input limits, rate limits, privacy of logs and provider context, and settings/docs for declared retention.
3. Run focused regression tests for provider-disabled and privacy-sensitive paths.

**Verify** — Verify all nested resources with two users, owner-wide deletion and credential invalidation, expiry cleanup, log and provider-context redaction, and manual operation with provider consent or access absent.

**P01, P06, P10, P14, A01, A03, A08, A10.**

#### B19

**Verify deploy and restore**

**Start when** — B18. Remote HTTPS also requires an authorized deployment target.

1. Ship reproducible Docker Compose setup, migrations, TLS/proxy configuration and health/readiness endpoints. Document configuration, startup, upgrades, rollback and backup/restore.
2. Prove fresh local deployment and persistence through restart. Back up and restore expendable test data.
3. On an authorized target, verify HTTPS, allowed host/proxy settings and normal API accessibility. Record target and deployment revision in verification notes.

**Verify** — Run Compose config, clean migration, `manage.py check --deploy --fail-level WARNING`, readiness and API smoke. Verify test restore, restart persistence and absence of secrets in logs. Keep HTTPS verification pending if access is absent.

**P01–P14 operational support, backend prerequisite for A12.**

#### B20

**Run the API demo and live provider checks**

**Start when** — B18 and B19 local startup. Final readiness also requires the remaining B19 evidence.

1. Publish a validated OpenAPI artifact and a reproducible API walkthrough using fictional accounts, tasks and audio. Exercise the full capture → plan → confirm → execute → learn → replan loop and a manual fallback.
2. Run the deterministic A01–A11 API smoke and the separate live LLM/STT cases in §6 when authorized. Record exact commands/scenarios, SHA, model IDs, outcomes and remaining limitations.
3. Review the §7 matrix against collected evidence and the §8 exit criteria. Report backend readiness and the remaining Android checks to the owner.

**Verify** — Run the complete §5 checks and verify API demo, provider and deployment evidence. Record any missing provider or deployment access as pending and finish independent verification work.

**P01–P14 and backend portions of A01–A12.**

**Milestone M5.** Backend readiness review with evidence for P01–P14 and the server side of A01–A12. The state of live and remote verification is explicit.

## 5. Commits, PRs and GitHub CI

- Every author commit, including AI-generated changes, is self-contained and adds or updates automated tests that exercise its change. Include the regression case with the fix and tests for success and relevant failure paths with each behavior change. For workflow, configuration and documentation changes, use executable checks that match the changed contract, such as a schema check, workflow check or a tested setup/demo command. Run checks locally before committing. The PR links task and P/A IDs, explains observable behavior and contract/migration changes, and records the relevant test cases, commands and results. An authorized human reviewer checks that tests would catch the reported problem and that existing assertions, permissions and CI checks are preserved where the approved change does not require updating them.
- Publish implementation on topic branches using normal pushes. All changes to the confirmed default branch land through GitHub PRs. Block force pushes on the default and topic branches through an all-branches ruleset where supported. Require PR review, resolved conversations, dismissal of stale approvals and up-to-date required checks on the default branch. Configure designated maintainers for workflow, CI policy and ownership-file changes. Apply protection to maintainers and automation with no routine bypass. Use ordinary follow-up commits and merge default into topic branches to update them. If a pushed branch contains a broken historical commit that fails the per-commit gate, publish a corrected history on a new branch and link the replacement PR. Keep the original history intact. Confirm maintainer access and plan support before treating this as enforced. [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches), [GitHub ruleset rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
- Run GitHub Actions on `push` to branches and `pull_request` updates targeting the default branch. GitHub push runs are tip-based by default. In B03 enumerate newly added commits for each push range and enumerate PR-only commits relative to the base, including commits first uploaded in a batch. For a new topic branch use its history difference against the default branch. On the PR also test the proposed merge result against the current base. Run the same repository lint and test commands on each SHA, reporting it in output. Install each revision's locked dependencies and isolate its test database. Handle insufficient history, missing workflow setup after bootstrap, and failed or skipped checks by failing the required gate. Keep two stable required checks, `backend-lint` and `backend-tests`, that fail if any applicable SHA fails. Use no path filters on required checks. During initial setup, verify the checks on the bootstrap feature branch, then require them for the opening PR before merge. [GitHub Actions event and SHA semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows), [Required-check troubleshooting](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks).
- Use an Ubuntu runner with a PostgreSQL service on the chosen major version. Gate with Ruff lint and format, Django checks, missing migration detection, fresh migration, strict OpenAPI validation and pytest. Use read-only workflow permissions, pin actions to full commit SHAs and keep CI isolated from production credentials and data. Unit/API tests fake LLM and STT at adapter boundaries. A paid smoke runs independently in an authorized environment. Protect changes to the workflow and invoked scripts through review. [PostgreSQL services in Actions](https://docs.github.com/en/actions/tutorials/use-containerized-services/create-postgresql-service-containers), [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use).

### Verification commands to deliver

The following are planned commands run from the verified DayFlow root after the indicated tasks. Dev/test settings and the demo README will specify the environment variables and a dedicated test database.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
docker compose config --quiet
docker compose up -d db
uv run --locked python backend/manage.py check
uv run --locked python backend/manage.py makemigrations --check --dry-run
uv run --locked python backend/manage.py migrate --noinput
uv run --locked pytest
uv run --locked python backend/manage.py spectacular --file /tmp/dayflow-openapi.yaml --validate --fail-on-warn
```

In pytest, keep domain unit tests for interval normalization, validation, risk and learning calculations. Use DRF API tests for normal entry points and account boundaries. Exercise true concurrent writes with transaction-enabled PostgreSQL tests. Run a focused slice with `uv run --locked pytest -k '<feature_or_scenario>'`, then run all checks. B20 adds an A01–A11 API smoke using the same public routes, with explicit fake or live mode and a separate test account for ownership assertions. Track verification mode and outcome per A-ID. B19 runs `manage.py check --deploy --fail-level WARNING` with production settings and the documented deployment variables.

## 6. Provider verification, deployment and API demo

**Provider calls.** Build prompts from current server data with a versioned schema and bounded recent context, and send only relevant owned records. Use typed references for facts and evidence, and render important totals, estimate ratios and deadlines from deterministic server values. Keep account email, secrets, raw audio, unrelated history and full transcripts out of LLM context. Disable response storage where supported and document the configured provider terms and retention for each endpoint. Keep provider keys server-side. Logs contain request IDs, timings, schema version, outcome and token usage when available. Skip full prompts, uploads, transcripts and credential material in logs. The orchestrator owns the total request deadline and attempt budget. Allow at most two schema/domain repair retries beyond the initial attempt within that deadline, return a safe error after exhaustion, and bound transient retries within the same budget. Handle refusal and permanent configuration errors directly. Briefing and immediate progress recording work independently of provider availability. [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data).

**Live smoke.** Run with provider budget approval and expendable fictional data. Record date, deployed commit, configured models, cases, status, retries/latency and actual results in development notes without retaining private payloads. Treat absent credentials or model access as unverified. Run at least these checks.

1. A02/A04/A11. Ask the real LLM to plan using constrained windows and low energy. Assert the server accepts only valid schedules, reports deferrals and verified risks, and shows a valid alternative when meaningful or a specific infeasibility response. Reject and confirm separate previews and check authoritative state.
2. A03. Upload a short consenting or synthetic spoken M4A/AAC sample using the real STT API. Check the key content in the transcript, edit the text, send it through the real assistant, then verify the task/schedule change exists only after confirmation. Exercise the parallel typed route and sample multilingual speech if available. Include WAV in automated format coverage.
3. A06/A08. With a labeled fixture history, record new real API execution feedback, replan using the real LLM, and verify locked/completed blocks, updated learning context, grounded rationale and ability to override or decline the suggestion.
4. A10. Exercise forced timeout/malformed replies through deterministic fault injection, and verify actual live authentication and request/response behavior separately. Check manual operations before and after the failures.

**Deployment.** Use a Linux container for Django behind an HTTPS reverse proxy with PostgreSQL on private ingress and a persistent volume or managed PostgreSQL. Separate production, CI and demo users, storage and configuration. Configure allowed hosts, permitted origins where applicable, secrets, trusted proxy settings, timeouts/body limits and DB backups. Document migration order, rollback/restore, health and readiness probes, and evidence from a clean deploy and restart. A test deployment may be local if no authorized remote is available. Record HTTPS verification against a reachable host as pending in that case. No Android runtime is needed to exercise HTTPS routes.

**API demo.** From a clean test database, document startup and migration, load clearly labeled fictional data for two accounts, and walk through login, task and day inputs, voice-file transcription and edited text, preview/alternatives/risks, manual editing and confirmation, early finish and need-more-time, stale proposal rejection, replan and briefing. Include opt-out or estimate override and a manual plan during a forced provider failure. Compare key state before and after requests and reload after restart. Provide copyable HTTP examples and assertions with masked secrets, relative fixture deadlines and a deterministic clock in tests. Use an expressly labeled shorter timeline or retrospective sample data for the demo. Demo fixtures remain separate from any student pilot.

**Retention defaults for review.** Start with a proposed 30-day TTL for assistant messages/drafts that carry user text, an expiring confirmation window documented in the API, and a 30-day learning aggregation horizon. Store execution/plans for history until the user exercises deletion. Clearing learning sets a cutoff and clears/invalidates linked personalization artifacts so that previous evidence cannot return through assistant context. An account deletion removes both account and owned live records. Document the deployment's backup retention, expiration and procedure for applying deletions after a restore. Run expiry cleanup through a documented maintenance command.

## 7. Acceptance traceability and Stage 2 handoff

| Product | Stage 1 tasks | API or integration proof |
|---|---|---|
| P01 | B04–B05, B18–B19 | Authentication, persistence/reload, nested isolation, account deletion. |
| P02 | B05, B16 | Manual task lifecycle and confirmed assistant edits preserve estimates and deadlines. |
| P03 | B06, B13, B16 | Day inputs, energy budget, day timezone, empty/unknown and current briefing. |
| P04 | B07, B14–B15, B20 | Real LLM produces verified schedule from owned constraints. |
| P05 | B07–B08, B15 | Preview, manual edit, lock, reject and atomic idempotent confirmation. |
| P06 | B14, B16–B18, B20 | Text assistant, real STT file upload and independent edited transcript submission. |
| P07 | B10–B11 | Sessions, explicit outcomes, progress and planned versus actual persistence. |
| P08 | B11, B13 | Reminder inputs, stale/duplicate replies and eligibility updates. |
| P09 | B07–B08, B10–B11, B15 | Replan from verified progress with immutable past/locked blocks. |
| P10 | B12, B14, B18 | Bounded learning context, refreshed inputs, opt-out and clear. |
| P11 | B07, B09, B15 | Up to two valid alternatives or specific infeasibility and choices. |
| P12 | B09, B11, B13 | Deterministic cumulative warnings, unknown capacity and distinct late states. |
| P13 | B13 | Read-only briefing, energy update and explicit generation path. |
| P14 | B12–B15, B20 | Inline explanation DTO with verified evidence and user override. |

| Scenario | Stage 1 evidence | Deferred to Stage 2 |
|---|---|---|
| A01 | B04–B05, B19. Create, reload across API/server restarts, reject another account. | App restart, secure token persistence and task views. |
| A02 | B06–B07, B14–B15, B20. Real LLM with low energy, explicit capacity and verified deferrals. | Enter check-in and see draft in the app. |
| A03 | B08, B16–B18, B20. Real prerecorded audio, edited/typed text request and unchanged authoritative state before confirm. | Microphone permissions, recording, cancel, editable transcript UI and fallback. |
| A04 | B09, B15, B20. Known shortfall, feasible alternative or honest infeasibility, unchanged deadlines. | Warnings and option selection UI. |
| A05 | B10–B11. Pause/resume, early finish, persisted original/actual values and reminder cancellation inputs. | Cancel scheduled notifications on device. |
| A06 | B10–B11, B15, B20. Need-more-time, stored facts, verified diff and fixed work preserved on replan. | Android reminder action, cadence and reminder reconciliation. |
| A07 | B09–B11. No reply remains unknown, no actual time fabricated, independent overdue and late-block facts. | No-response behavior and timeline/deadline display on device. |
| A08 | B12, B14–B15, B20. Labeled comparable fixture evidence, bounded context, estimate explanation and override. | Show explanation inline and override in the app. |
| A09 | B06, B11, B13. Briefing and preferences, update energy and explicitly generate, manual flow with reminders disabled. | Morning local tap, permission denial, display and notification settings. |
| A10 | B08, B14–B18, B20. Failure, bounded repair, retry and unchanged active plan, manual controls via API. | Android loading, failure, retry and typed/manual paths. |
| A11 | B07–B08, B15. Validate both candidates, edits, locks, rejection and stale confirmation. | Review, comparison and edit/lock interactions. |
| A12 | B19–B20. Reproducible server, reachable HTTPS when access is supplied and API demo. | Installable APK and full real Android end-to-end run. |

Stage 2 uses OpenAPI-typed DTOs, HTTPS and OS-backed token storage. The client owns recording, editable transcript form, permission flows and best-effort local scheduling. Use authoritative plan/session revisions and relevant timestamps to reconcile ordinary local reminders after plan or execution changes and on launch/foreground. Queue no speculative writes while offline and label any cached plan stale. The transcript upload contract supports Android Expo M4A/AAC and the reminder API supplies the inputs to `expo-notifications`. [Expo Audio](https://docs.expo.dev/versions/latest/sdk/audio/), [Expo Notifications](https://docs.expo.dev/versions/latest/sdk/notifications/).

## 8. Risks, owner decisions and exit criteria

| Risk or decision | Action and evidence needed |
|---|---|
| Stage 1 authorization and Git root | Product owner reviews this plan. B01 verifies the authorized DayFlow checkout and its real default branch before any Git writes. If the current mount is the only available view, obtain access to a correct checkout. |
| Enforcing PR-only and no force pushes | Maintainer needs GitHub settings access and a repository plan supporting required rules at the actual visibility. If GitHub cannot enforce the rules, record B03 as pending and ask the owner to supply access or decide how to establish enforcement. |
| Docker socket and PostgreSQL test access | Compose reached the engine with permission. Recheck access after handoff and use the B02 PostgreSQL service or an authorized Linux environment. A green test run must exercise PostgreSQL. |
| Ambiguous or invalid plan, scarce free time, concurrent changes | Clarify deadlines and estimates, allow explicit deferral and late-work decisions, run shared validators, require refresh on revision conflicts, and keep the manual loop usable. |
| Model access, infrastructure or cost | Owner supplies authorized credentials/project spend limit for B20 and an authorized deployment target for B19. Prove deterministic behavior first. If a candidate fails quality, compatibility or cost checks, rerun the same smoke with a supported configured model within the approved budget. Document unverified live or remote steps explicitly. |
| Privacy defaults | Review processing acknowledgment, proposed retention and history-clear behavior here. Before public deployment, document approved provider settings, user-facing notices and backup retention. |
| Mobile stage | Product owner reviews backend evidence and separately authorizes Stage 2. Device/tool availability and Android integration are revisited then. |

**Backend readiness requires** completed Stage 1 task evidence and linked PRs, protected merges and confirmed CI outcomes, passing PostgreSQL-backed lint/tests and migrations, tested API and transactional/ownership failure paths, validated OpenAPI, reproducible Compose and API demo, and recorded real LLM/STT and deployment results. Maintain status in README and link PRs and verification evidence. Record limitations and owner-approved deviations alongside the evidence. Missing live services or remote access remain explicitly unverified at the readiness review. Report any such remaining condition before requesting Stage 2 authorization.

**Full MVP release requires** completion of the Android evidence in §7 and P01–P14/A01–A12, or documented owner-approved deviations, including APK and real-device demo. Record any student pilot separately.
