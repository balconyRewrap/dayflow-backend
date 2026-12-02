# DayFlow — Technical Specification

**Version:** 1.1 · MVP baseline, backend-first delivery · 2026-12-02
**Audience:** Codex and development team
**Companion:** `PRODUCT_SPEC.md` (source of truth for scope and user behavior), `AGENTS.md` (development rules).

This describes architecture, boundaries, invariants, integration contracts and test expectations. It is not a prescriptive file-by-file implementation plan. Proposed endpoint/model names and example schemas are illustrative; Codex should choose concrete implementation details after inspecting the repository and present a plan before implementation. Preserve the behavior, invariants and required stack.

## 1. Fixed technical direction

| Concern | Decision |
|---|---|
| Client | React Native, Expo, TypeScript; Android installable APK is the delivery target |
| Navigation | Expo Router recommended; choose a current compatible navigation setup |
| Server | Django + Django REST Framework, Python |
| Persistence | PostgreSQL, Django migrations |
| AI scheduling | LLM generates concrete schedules and assistant responses; backend verifies them |
| AI integration | Server-side provider adapter; real structured output/function calling API; configurable provider/model |
| Speech-to-text | External transcription API; record on device using `expo-audio` (or compatible Expo-native equivalent) |
| Notifications | Local scheduled reminders via `expo-notifications`; best-effort delivery |
| Validation | Python application services, schema validation (Pydantic or equivalent), transaction-safe database updates |
| Deployment | Docker Compose recommended for backend/PostgreSQL and HTTPS endpoint for real-device testing |
| Tests | Automated backend unit/integration tests; mobile checks and physical Android E2E smoke test |

Use supported compatible versions and lockfiles. Do not select exact dependency versions solely from this document. Start by inspecting SDK requirements, build environment, existing repository and current official docs. Official reference entry points: [Expo](https://docs.expo.dev/), [Expo audio](https://docs.expo.dev/versions/latest/sdk/audio/), [Expo notifications](https://docs.expo.dev/versions/latest/sdk/notifications/), [DRF](https://www.django-rest-framework.org/), [OpenAI structured output](https://developers.openai.com/api/docs/guides/structured-outputs), [OpenAI transcription](https://developers.openai.com/api/docs/guides/speech-to-text). An OpenAI small structured-output capable model and `gpt-4o-mini-transcribe` are example providers; confirm availability, pricing, credentials and model compatibility during implementation. Do not hardcode a model into business logic.

## 1.1 Delivery order — backend first

The product owner explicitly chose sequential development: **complete and verify the backend before implementing any mobile frontend**. The full technical and product specifications remain authoritative; this section changes sequencing, not final scope.

**Stage 1 — backend:** Django/DRF/PostgreSQL, authentication, user-owned data, all domain APIs and state transitions, LLM and STT adapters, proposal and confirmation flow, deterministic validation, execution records, personal learning context, deadline evaluator, briefing data, and progress/reminder-related API contracts. Work incrementally with unit and integration/API tests. Deliver a documented API schema (OpenAPI or equivalent), reproducible local/deployed backend setup and demo data, API-level end-to-end walkthrough, actual test results including real LLM/STT smoke tests if credentials are available, and known limitations. Test notifications indirectly through payloads/plan state and progress APIs; local device scheduling is a mobile responsibility. An APK, live Android notification delivery and mobile screens are not Stage 1 criteria. If real external credentials are missing, explicitly report that part as unverified, not completed.

**Backend readiness gate:** required backend behaviors are implemented, tested and documented; API contract is sufficiently stable for client work. Map product acceptance requirements to verified backend components vs deferred device/client checks. Do not start mobile scaffolding or code until the user authorizes Stage 2. Do not call the whole MVP done at this gate.

**Stage 2 — mobile:** plan and implement Expo/React Native client against the verified API, including recording, transcript UI, confirmation/replanning, local reminders and Android APK. Run real-device end-to-end verification for remaining acceptance scenarios. Preserve backend API compatibility or make agreed revisions with tests. Final MVP delivery includes both stages.

Initial `IMPLEMENTATION_PLAN.md` must detail backend tasks only; a high-level mobile integration outline is useful, but detailed mobile task decomposition comes after Stage 1. No Android environment is required for backend planning or development.

## 2. Logical architecture and responsibility

```text
Android client (Expo / React Native)
  | HTTPS JSON REST, multipart audio, authenticated requests
  v
Django REST Framework
  |-- account / task / availability / check-in / session services
  |-- planning orchestration
  |     |-- context builder + learning summary + deadline risk evaluator
  |     |-- LLM provider adapter --> external LLM
  |     |-- schema validation + deterministic business-rule validator
  |     |-- preview/proposal store + atomic commit service
  |-- assistant orchestration (bounded tools/operations)
  |-- transcription service --> external STT API
  |-- PostgreSQL (source of truth)
  ^
Local notification responses and ordinary UI actions
```

The mobile client renders server state and maintains temporary form, recording and reminder state. The API owns authorization, domain rules, storage, actual history, inference context and proposal confirmation. The LLM owns suggested schedule construction, natural-language interpretation and explanations; Python does not need to implement an optimization algorithm, but owns validation and simple deterministic risk/summary computations. Never let a model run arbitrary code, SQL or make direct writes. No direct provider calls from the APK. No Redis, Celery, microservices, RAG, vector store, fine-tuning, server push infrastructure or custom scheduler required. Add infrastructure only if an actual blocking requirement justifies it.

Suggested repository layout (adapt to existing repo): `backend/` (Django project + account, task, planning, execution and assistant domain services), `mobile/` (Expo app/routes, reusable UI, API client, features), root docs/ and setup config. Keep business logic outside views/components. Avoid splitting services into separate deployable applications.

## 3. Domain data and invariants

Normalize persisted state; do not rely on LLM chat history as the database. All user-owned objects carry a user relationship or unambiguous owner through a parent. Use stable IDs (UUIDs or validated DB IDs), created/updated timestamps, UTC instants for scheduling/events and the user's IANA timezone for local dates/display. Use minute-based integer durations, not floating-point hours. Record source and revision where needed. All fields below are conceptual, not mandatory class names.

| Entity | Core data / responsibility |
|---|---|
| Account / Preferences | Identity, timezone, reminder enabled/cadence/default morning time, history usage opt-in/out, adjustable default planning heuristics |
| StudyTask | Title, optional description, subject/activity type, base estimated minutes, remaining estimate, priority, cognitive load, optional due timestamp, status, allow split; owner; timestamps |
| AvailabilityWindow | Owner, local date, available start/end; optional unavailable intervals or normalized representation; distinguish confirmed empty day from unknown date |
| DailyCheckIn | Owner + local date; latest energy label, chosen high-load minute budget, optional note, timestamps; store changes as needed for historical context |
| DailyPlan / PlanRevision | Owner + local date, revision, draft/confirmed/superseded state, context/revision snapshot, generated/manual source, active version, selected strategy, timestamps |
| PlanBlock | Plan version, task reference or rest block, start/end, load snapshot, planned minutes, locked flag, links to original allocation and actual sessions as needed |
| PlanProposal | One or two validated draft candidates + proposed task/check-in changes, explanations, risk flags/unallocated work, base state revision, expiry/status; can be persisted or represented securely server-side |
| StudySession | Owner/task/block reference; actual start/end, active minutes or self-reported duration, pauses or equivalent elapsed accounting, original estimate/planned allocation snapshots, completion state, optional actual load/energy, timing source |
| ProgressCheckIn | Session/block link, timestamp, response (on_track, completed, need_more_time, not_started, need_break, harder, energy_changed, etc.), optional remaining minutes/reason/energy; no-response/unknown handled separately |
| AssistantConversation / Message | Limited planning conversation and proposed actions; user role, transcript/text, timestamps, optional draft ID; retention/clear controls |
| Learning summary | Derived per-user aggregates; can compute on demand instead of separate persistent LearningProfile table |

Task statuses: pending, in progress, completed, archived (or equivalent). Session states: not started/unknown, active, paused, finished, ended incomplete, cancelled. A finished **session** may leave its overall task incomplete. Flags for late schedule execution, unconfirmed overdue deadline and reported deadline miss should be separate derived/recorded facts. Do not collapse all into one status.

- Only one active confirmed plan for a user/date; old plan versions and actuals remain traceable when replanning. Preserve blocks/history that occurred before the replan boundary.
- Active session/pause transitions are checked; at most one active study session per user in MVP. Start/pause/resume/end events are persisted or stored with sufficient timestamps for deterministic actual active duration. Session finish is idempotent and cannot count time twice.
- If a user missed a tap and reports a duration later, store it as self-reported; do not fabricate a timestamp from the planned end. Incomplete sessions may inform interruption patterns but not completed-task duration ratios.
- Store original task estimate separately from confirmed adjusted estimate/remaining work and allocated block minutes; maintain immutable snapshots on execution records. Edits cannot rewrite prior observations.
- For a split task, use the same StudyTask ID across multiple time blocks; completed total actual active time aggregates once when whole task is confirmed complete. No semantic subtasks.
- Backend recomputes totals, load, deadlines and derived fields; never trust model/client totals. Serialize state updates with transaction and optimistic revision check. Enforce ownership in queries, including nested IDs; do not expose another account's objects.

## 4. API surface (illustrative contracts)

Use versioned DRF routes and consistent error bodies. Final resource names and endpoints can change; avoid duplicating actions unnecessarily. Generate or document API schema for client types.

| Area | Example API / action | Behavior |
|---|---|---|
| Account | `POST /api/v1/auth/register`, login/token refresh, `GET/PATCH /me` | Authenticated identity/preferences, token lifecycle |
| Tasks | `GET/POST /tasks`, `GET/PATCH /tasks/{id}` | Task CRUD/soft archive; complete/reopen through explicit action if needed |
| Availability/check-in | `GET/PUT /availability/{date}`, `GET/PUT /check-ins/{date}` | Validate intervals, confirm editable energy budget; missing vs empty date |
| Plans | `GET /plans/{date}`, `POST /plans/generate`, `POST /plans/replan` | Active plan; generate validated preview(s) for current revision; never silently commit |
| Confirmation | `POST /proposals/{id}/confirm`, `POST /proposals/{id}/reject` | Confirm a candidate and any explicit edits atomically; reject stale/invalid proposal |
| Manual plan edit | `PATCH /plans/{id}/blocks/{id}` or draft amendment | Validate manual edits and lock changes; revision-safe commit |
| Sessions | `POST /sessions/start`, `/sessions/{id}/pause`, `/resume`, `/finish` | Explicit execution actions, actual timing, remaining work/completion |
| Progress | `POST /progress-check-ins` | Record feedback including not started, unknown outcome, need more time; client offers replan only when appropriate |
| Assistant | `POST /assistant/messages` | User message, current context, clarification/reply/proposal; no unconfirmed mutation |
| STT | `POST /assistant/transcribe` (multipart) | Authenticated short audio upload -> editable transcript; no automatic plan generation |
| Briefing + risks | `GET /briefing/{date}` or included in plan/task API | Persisted today plan, current tasks, calculated risks; trigger LLM only on explicit request |
| History controls | preference update, clear history, account/data delete | Per-user opt-out, explicit deletion and retention behavior |

Use a standard mobile-suitable authentication approach (e.g. short-lived access token + refresh token); choose compatible libraries after inspecting environment. Protect all user-specific routes with permissions. Store tokens in OS secure storage rather than plain persistent client storage; no credentials in repository, app config, client bundle or logs. For every write, accept/request IDs that allow safe retry where duplication is harmful. On stale revision return conflict (e.g. 409) with refresh/replan instructions. On invalid input return field errors; on AI/STT failure return a readable retriable error; on auth failure reauthenticate or refresh. Avoid leaking provider internals or data.

## 5. LLM pipeline (core feature)

### 5.1 Context construction

Build structured, bounded context from authenticated current database records, not arbitrary mobile-provided full state. The server supplies a current instant/timezone, selected date, confirmed free intervals, known busy intervals and upcoming confirmed availability; tasks with IDs, deadlines, priority, base estimate, current remaining estimate, cognitive load, split permission and type; current plan/version with past, locked and active blocks; actual session facts and confirmed daily energy/high-focus budget; deterministic deadline risk output; learning summary if enabled; recent relevant assistant messages and current user request. Include an explicit list of unknown fields, if necessary. Set a prompt/context schema version. Do not send account email, secrets, audio files, unrelated private history or all past transcripts to the LLM.

### 5.2 Model operations

Use strict structured outputs and/or function calling with a limited allowlist. Example operation families: create/update task draft, update availability/check-in draft, generate/replan, explain plan, ask clarification. The LLM can propose multiple related operations and one or two schedule candidates. IDs for newly proposed tasks need temporary local references resolved on confirmation. Model must not create unknown task IDs, invent availability, change hard constraints, silently shift external deadlines, execute DB writes or call arbitrary tools. Treat task text, transcripts and model output as untrusted data; system constraints remain authoritative.

For scheduling, use one structured response or a small bounded staged flow. If the user requests changes to tasks/availability/energy, validate the provisional state in memory before generating a plan for it. Preserve all facts on explicit confirmation only. Model responses may return `clarification`, `explanation`, `proposal`, or `infeasible`; no need for a heavyweight agent framework. Keep context/history sufficient for follow-up questions but bounded. Prefer an economical model for MVP; verify output quality with representative test cases.

Illustrative plan response (schema example, not copy-paste implementation):

```json
{
  "kind": "proposal",
  "base_revision": "opaque-server-revision",
  "message": "I suggest prioritizing the programming assignment.",
  "proposed_changes": [],
  "candidates": [
    {
      "strategy": "balanced",
      "date": "2026-12-02",
      "blocks": [
        {"type": "study", "task_id": "T1", "start": "2026-12-02T09:00:00+01:00", "end": "2026-12-02T10:00:00+01:00"},
        {"type": "rest", "task_id": null, "start": "2026-12-02T10:00:00+01:00", "end": "2026-12-02T10:10:00+01:00"}
      ],
      "unallocated": [{"task_id": "T2", "remaining_minutes": 60, "reason": "High-focus budget reached"}],
      "estimate_suggestions": [],
      "explanation": "T1 is more urgent and fits your chosen budget."
    }
  ]
}
```

Server adds verified totals, task/load labels, canonical risks, IDs and revision metadata for the UI. Estimates may be proposed in an explicit field (old value, proposed value, evidence count, reason). The LLM must not invent historical evidence; server can associate facts/evidence identifiers and use deterministic values for numeric explanatory claims. If user declines changes, no estimates or plan revisions are applied.

### 5.3 Deterministic validation

Schema parsing is necessary but not sufficient. Implement a domain validator reusable for AI plans, manual editing and confirmation. Validate each candidate independently:

1. Correct owner, allowed references, valid draft IDs, no completed/archived task scheduled unless explicitly reopened; no unauthorized edits to settings/tasks.
2. Local date/time conversion valid; start < end; no past blocks generated during replan; timestamps map to the requested user-local day; no overlapping blocks; study blocks are inside confirmed free windows and outside busy intervals. Breaks count against time or are explicit free gaps; no fabricated availabilities.
3. Preserve past/locked blocks and current active session; do not move or count actual history twice. Fixed blocks are validated against the base state. Existing past violations are recorded, not retroactively altered.
4. Task load comes from approved stored/provisional data, not a model-assigned label that bypasses constraints. Sum remaining planned high-load minutes + actual/committed high-load minutes in day, without double counting. Honor chosen budget; if actual high-load exceeds it already, allow no additional flexible high-load work and warn (do not erase existing work). If locked/active commitments already cause infeasibility, ask user to unlock or revise constraints.
5. A gap/rest of at least 10 minutes between consecutive high-load study blocks is the proposed default; input rules are explicit and editable. Apply equivalent logic around locked blocks. Prefer balance and rest rather than filling every spare minute.
6. Respect task remaining estimate and splitting permission. Multiple blocks consume only the remaining duration; if an estimate adjustment is proposed, validate the approved provisional estimate and present it explicitly. Account for all eligible work as allocated, partly allocated or explicitly left unscheduled; no silent drop or duplicate booking. No unreasonable extra allocated time without explicit estimate proposal.
7. Detect allocation beyond task deadlines. Do not silently schedule overdue work as on time: highlight already-overdue or infeasible tasks and require an explicit late-work choice when appropriate. Keep academic deadline unchanged. Only claim deadline risk based on verified facts/assumptions, distinguish unknown.
8. Verify computed totals, proposed changes and unallocated remaining minutes; numeric explanations derived from validated data. Candidate(s) share the same user constraints unless user explicitly changes them. Alternative with infeasible hard constraints is not valid.

On invalid/malformed output: return detailed machine-readable validation errors to the model for bounded repair (e.g. at most two retries after initial response), using same verified context and no writes. If still invalid, return a user-visible error/clarification or no feasible plan; preserve previous confirmed plan and manual functionality. Handle provider timeout, rate limit, refusal, malformed output, truncated JSON, and cancellation without leaving partial records. Do not indiscriminately retry permanent errors. No persistent LLM writes while generating/repairing. Logs record non-sensitive diagnostics, latency, request IDs, schema version and token/cost metadata if supplied; do not log full user prompts/audio by default.

### 5.4 Confirmation, revisions and race conditions

Proposal holds base version or fingerprint of relevant tasks, progress, availability, check-in and current plan. If state changes while waiting (e.g. session completion), reject a stale confirmation and ask to regenerate. On confirm: reload authorized current state, verify revision and re-run validator, apply explicitly approved resource edits and selected plan revision in one transaction, mark previous plan superseded where relevant, preserve actual/history references, return new authoritative state. Confirmation idempotent; double tap/retry does not create duplicates. Rejecting/discarding draft does not affect active data. Manual edits also go through validation/revision control. Client reschedules local reminders from returned state, not from stale model output.

## 6. Deadline risk logic (simple deterministic checks, not a solver)

Calculate risks for pending/incomplete tasks using now, deadlines, outstanding confirmed estimated work, confirmed future availability and locked commitments. Use upcoming 7 days (today + next seven local dates) when availability exists. Do not assume missing date has zero/free study time. Confirmed empty days count as zero. Subtract time already elapsed, busy intervals, non-study commitments and fixed study allocations as appropriate; avoid double counting work assigned to the task. Deduplicate overlapping windows. A simple earliest-deadline cumulative demand vs confirmed usable capacity check provides necessary time-fit warning (not sufficient to prove feasibility). Also surface validated plan-specific high-load conflicts and task due before allocated end.

Outputs: `overdue` (not recorded complete past due, distinguish explicit missed report), `at_risk` (known shortfall or demonstrated constraint conflict), `insufficient_information` (needed availability/estimate unknown), or `no_known_time_conflict` (not a guarantee). Explain minutes shortfall where calculable; avoid numeric shortfall claims if important future availability is unknown. A known conflict in confirmed current plan can still be warned about. LLM may describe options; server supplies verified numbers. Do not change deadlines or promise completion.

## 7. Progress, notifications and learning loop

### 7.1 Recording actual performance

Actual timing uses persisted server/client event timestamps with validation, not a fragile foreground timer. Compute active minutes = actual elapsed time minus pauses, summed without overlap; distinguish measured sessions and retrospective self-reported durations. Keep original estimated minutes at task inception/confirmed start, planned minutes per block, revised estimate/time and actual minutes separately. For partial work, user gives remaining estimate or leaves it unknown; elapsed does not imply percent done. Completion explicitly reported. Record voluntary reasons, load and energy, scheduled-vs-actual deviation and timestamp. Use UTC for arithmetic; local times for grouping/UX. Handle duplicate notification taps, sessions across app restarts, invalid negative intervals and server/client clock differences.

### 7.2 Local notification behavior

Use Expo notifications with permission, channels and ordinary local date/interval scheduling; no background AI calls or reliance on exact delivery. On confirmation, sync one-shot notifications for currently relevant study blocks: approximately at 30-minute cadence and planned end; deduplicate when close, skip known breaks; if active session starts later, pause/resume or ends, update/cancel related notifications. Store device notification IDs keyed to plan revision/block/session and reconcile on app launch/foreground; obsolete notification responses must not overwrite newer state. Short blocks may only need end check. Enable actions/route into task progress screen; sync feedback to API and show explicit failure/retry if offline. If direct background action handling is unreliable on the supported device, open the relevant screen and confirm there. Notification denial and delivery delay must be graceful. Configurable local morning reminder opens Today; generate plan only when user asks. No OS exact-alarm permission requirement for MVP unless actual testing demonstrates necessity.

### 7.3 Learning summary computation

On plan/replan, derive bounded aggregates from recent (suggested 30-day window) user-authorized data. Using per-task completed work across sessions prevents many partial blocks from masquerading as many independent task samples. Only complete records with positive, comparable original estimates and credible total active duration allowed in duration-ratio samples. Group by activity type (and optional complexity if sufficient samples). For each group compute count, median(actual active minutes / original estimated minutes), typical duration and optional recent feedback patterns. Start applying a pattern only with e.g. >=3 comparable valid completions; smaller samples are low-confidence/insufficient and not used as stable claims. Retain distinction between measured and self-reported durations. Avoid overclaiming correlations or inferring best time-of-day from confounded/sparse data. Exclude unknown/no-response and incomplete tasks from completed ratios; retain separately for explicit interruption evidence. Include last few relevant reported reasons if useful. No cross-user profile, no medical inference and no model training.

Illustrative context field (fictional data):

```json
{
  "learning_summary": {
    "window_days": 30,
    "groups": [
      {"activity_type": "programming", "completed_sample_count": 5,
       "median_actual_to_original_estimate_ratio": 1.5,
       "suggested_use": "consider longer allocation; request confirmation"},
      {"activity_type": "reading", "completed_sample_count": 4,
       "median_actual_to_original_estimate_ratio": 0.75,
       "suggested_use": "consider shorter allocation; request confirmation"}
    ],
    "recent_reported_patterns": ["Several longer high-load sessions ended with an explicit request for a break."]
  }
}
```

Do not multiply the stored estimate again on every replan; compare to the immutable baseline and only propose meaningful adjustment once per current task/version. After new reported results, next context is refreshed. User can override and opt out; clear learning history removes/marks prior execution records excluded from learning and future summaries, without silently deleting task definitions. Design actual implementation of retention/delete behavior transparently and test it.

## 8. STT, assistant and client details

Record on explicit user action; request mic permission in context; show timer/cancel and prevent duplicate uploads. A short size/time limit (e.g. 60 s initial default) is sufficient; validate MIME + supported format + size server-side and use request timeout. Use external provider adapter; delete temporary audio locally/server-side after processing where possible, no persistent recording archive. Return transcript for review/edit before sending as LLM input. No saving of raw audio to database or analytics. Notify user that audio/text is processed by external AI providers; never promise provider-side deletion/retention guarantees beyond verified configuration. If STT fails, show retry and typed path.

Mobile client has typed DTOs and API layer, form validation, loading/error/empty states, proposal confirmation UI, current timeline and upcoming deadline UI, explicit progress actions and opt-in notification settings. Use appropriate server-state/cache library if beneficial (e.g. TanStack Query) without duplicating server truth in global state. Cache persisted current plan for viewing if feasible; if offline, clearly label stale state, avoid committing phantom writes, retry or provide explicit manual entry after connection returns. A real offline-first sync engine not required. Timezone formatting tested around DST/offset. User-visible UI strings in English; provider-supported multilingual voice/text input can be used without added localization infrastructure.

## 9. Security, privacy and operational minimum

- Authenticated API, ownership checks on every nested resource, TLS for deployed API, secure credential storage; provider keys only in server environment. Supply `.env.example` with dummy names, never real values. Restrict allowed origins/hosts and configure production settings for public endpoint. Avoid debug mode in deployment.
- Basic rate limits and max input/audio sizes for provider endpoints; cap retry count and context length; sanitize errors and avoid unnecessary payload logs. Use provider budgets/limits where available. Treat external AI output and user text as untrusted input. Validate all changes.
- Clear explanation/consent for provider processing and optional history/reminders; no health/biometric records. Minimal data collection and retention policy; explicit user-controlled deletion pathway with ownership confirmation. Compliance claims require separate review, do not claim regulatory certification.
- Prefer dependable simple hosted Django + PostgreSQL; use migrations, health check, env-based configuration, database backups as appropriate and reproducible setup. Test Android device reaching HTTPS API (not host localhost); local dev may use documented emulator/device-reachable address. Do not expose dev server publicly without appropriate controls. Separate demo/test fixtures from production user data.
- Use real credentials supplied by authorized user only. If absent, mocks/fakes support local tests but real LLM/STT acceptance still remains incomplete; report blocker rather than pretend integration works.

## 10. Verification and handoff expectations

Release acceptance scenarios A01-A12 are in `PRODUCT_SPEC.md`. Include regression tests demonstrating:

- Ownership isolation, auth and input validation; invalid references and malformed provider response cannot write data.
- Schedule no-overlap, outside windows, invalid date, split/non-split, past/locked/active blocks, budget and rest constraints, overdue/unknown deadlines and impossible workload. Validate alternative independently; atomic confirm/revision conflicts, idempotent confirmations and reject/no writes. Repair flow exhaustion preserves active plan.
- Progress start/pause/resume/finish, early vs overrun, incomplete/unknown, no duplicate execution records, partial vs whole-task completion, actual vs original/planned durations; stale notification response. Notification permission denied, scheduling/cancellation, morning tap and normal cadence; physical Android checks with real device. Approximate timing is acceptable.
- Learning sample eligibility, medians, minimal samples, history opt-out, refreshed context after new progress, no repeated baseline inflation, truthful explanations tied to real/fixture records. Deadline risk known shortfall vs insufficient data.
- AI context contains only authorized relevant data and user rules, real provider structured-output flow on a test account; speech permission/record/transcribe/edit/text fallback and timeout. Mock provider for automated repeatable tests; real external services tested in documented smoke test.
- Mobile screen states, manual controls, user confirmation on AI draft, network/credential failure, app restart, build APK and run main demo against reachable backend.

Document environment setup (backend migrations and demo seed, Android build, API URL, env variables, provider configuration, test commands, how to run demo, known limitations). Deliver installable tested APK and backend deploy/run instructions. Track acceptance status and actual test outcomes; distinguish automated tests, live-provider checks, actual device tests, and future user validation. No fake passing results or hardcoded AI answers in main flow. Do not add code implementation tickets here: Codex should produce a backend-first `IMPLEMENTATION_PLAN.md` from this and product spec after inspecting repository, then implement only when authorized. Treat backend readiness and final Android MVP completion as distinct gates (see §1.1).
