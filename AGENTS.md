# AGENTS.md — DayFlow repository instructions

## Read first

- `PRODUCT_SPEC.md`: authoritative agreed MVP scope, behaviors, release acceptance scenarios.
- `TECHNICAL_SPEC.md`: technical architecture, required stack, invariants and integration expectations.
- `IMPLEMENTATION_PLAN.md`: backend task steps, dependencies, verification and acceptance.
- `README.md`: current task checklist, evidence links and handoff command.

If documents differ, follow the product scope in `PRODUCT_SPEC.md`, technical invariants in `TECHNICAL_SPEC.md`, and the user's latest explicit direction. Surface material contradictions instead of guessing. Document approved deviations. This file is intended for the root of the DayFlow repo alongside both specs.

## Development order — backend first (product-owner decision)

- Stage 1: design, implement and independently verify the complete Django/DRF backend for the agreed MVP. Include PostgreSQL, auth and ownership, task/availability/check-in APIs, LLM scheduling/assistant and verification, real STT integration, plan revisions, execution/history, deadline risks, briefing data, personalization, and notification-related API contracts. Use automated API/integration tests, a documented reproducible API demo and real-provider smoke tests; no mobile client is required for this stage. Mobile-specific recording, local notification scheduling and UI are deferred.
- Stage 2: React Native / Expo Android frontend, integration with the already working backend, physical-device checks and APK. Do not initialize, scaffold, implement or install dependencies for the mobile app until the user expressly authorizes Stage 2. A high-level future frontend integration outline/contract is enough during Stage 1.
- The backend-first decision concerns implementation order, not reduction of the full product scope. Preserve the whole-product requirements and API needs. Report backend-only readiness separately from full MVP completion (which requires Android).

## Resume backend work

The backend plan and tracker are already in the repository. A product-owner instruction to implement or continue unfinished tasks authorizes the applicable Stage 1 work. A request to review or refine the plan authorizes documentation work.

1. Read the specs, plan and tracker. Check the Git root, branch, remote, working tree and relevant PRs or commits available to you. Verify the checkout belongs to DayFlow before staging or pushing. Preserve existing edits. Use the existing owner implementation and tests where they satisfy the plan.
2. Reconcile the checklist with code and evidence. For an unchecked task with existing code, run its verification and implement the gaps. For a checked prerequisite with missing or contradictory evidence, verify it before relying on it. Reopen it with the specific gap if a check fails or the deliverable is absent.
3. Pick the first unfinished task whose implementation prerequisites are met. Read the whole task in the plan, implement its next steps through the normal API entry points, add or update tests, and run the targeted and common checks. If a task needs credentials, infrastructure, review or approval, record the missing step and continue with other authorized work whose prerequisites are available. Follow the plan's PR and readiness gates.
4. Update the README task line in the same PR. Record exact checks and observed results with links to the PR, CI or development notes where available. Use the README statuses and mark completion only when the task acceptance and PR workflow are satisfied. Keep task IDs stable. Update the plan when approved implementation decisions or dependencies change.
5. Continue until the requested scope is complete, the backend readiness review is reached, or every remaining task has a concrete blocker. At readiness, report verified results, open live or deployment checks and mobile-dependent acceptance. Begin Stage 2 only on separate product-owner authorization.

## Non-negotiable product boundaries

- MVP = Android study planner, not a website, universal life planner or health application.
- Backend Django + DRF + PostgreSQL; mobile React Native + Expo + TypeScript. Android APK. Reuse compatible existing code where possible, no unnecessary rewrites.
- Real LLM directly proposes schedules; Python validates all business constraints and handles persistence; do NOT build a bespoke optimization solver, fine-tune models or add a vector database/RAG.
- Real external speech-to-text, editable transcript, typed fallback. No real-time voice chat/TTS.
- Essential loop: capture tasks, energy and availability; plan and preview; confirm; execute; record progress and actual duration; replan; use history on next request. Include morning briefing, deadline risk and alternatives when meaningful.
- Use learning explanations inline; no dedicated analytics dashboard, generated semantic subtasks, full focus mode, health/wearables, payments, external calendar/Moodle integrations, game features or social functionality. Schedule splitting of the same task as allowed by user is not semantic decomposition.
- Self-reported energy and planning heuristics are not physiological/clinical measurements. No fabricated scientific claims or assumptions about users' actual capacity.

## AI and data guardrails

- LLM output is untrusted. Strict schema + deterministic business validation for AI and manual plans. User confirmation before AI proposals mutate task/plan/preferences. Use allowed IDs owned by authenticated user; read context from server state. Preserve confirmed history/locked blocks and reject stale proposals. Invalid result -> limited repair -> safe error, no corruption; manually editable app still works.
- Persist planned vs actual independently, actual start/end/pauses and reported outcome. No response != failed task. Late schedule != missed academic deadline. No invented measured duration. Learning summary uses comparable completed samples and count; avoid overclaiming, double counting or estimate inflation. Do not send all history to providers. Respect opt-out/deletion.
- API keys remain on server, never in mobile bundle, repository, prompts or logs. Validate size/time limits, bounded retries and timeouts. Avoid storing raw audio; tell users about external AI processing; no sensitive data logs. Protect nested resources and test account isolation.

## Engineering workflow

### Agent routing

- Codex and Gemini CLI use the project roles `routine_development`, `complex_development` and `critical_review`. Choose automatically. Handle small tasks directly when briefing a subagent would take comparable effort. Delegate a cohesive batch of well-defined CRUD, tests, docs or minor fixes to the routine role. Use the complex role for domain logic, integration, scheduling validation and difficult debugging.
- Escalate a failed routine attempt to the complex role with its diff, test output and unresolved question. Use critical review for material security, data-integrity or concurrency changes and unresolved high-impact failures. If a role or model is unavailable, use the next suitable available role or work directly with the orchestrator. Preserve the same verification.
- Default to one active delegate. Give each delegate a clear scope, task IDs, allowed files and a verification target. Use independent worktrees or branches if concurrent changes genuinely help. Keep one writer per file and never let workers publish, merge or rewrite branches. The orchestrator owns the tracker and reviews the diff, reruns relevant tests and records observed results before publishing through the PR workflow.

- Prefer simple, maintainable implementation over speculative abstractions. Use current stable compatible dependencies and official docs; lock dependencies. Follow existing repo conventions and any stricter applicable AGENTS instructions. No unnecessary infrastructure or parallel tech stacks.
- Keep views/controllers thin; place domain rules/AI orchestration/validation/learning summaries in testable services. Backend is source of truth. Use explicit DTOs/types in mobile. Database schema changes via migrations.
- Develop and verify incremental backend slices independently via automated API/integration tests and documented API smoke tests before building any UI. Mock AI/STT in deterministic tests; perform real-service smoke tests in Stage 1 when credentials/environment are available, and real-device smoke tests in Stage 2. Do not require Android tooling to finish backend-only work. No mock answers passed off as actual AI or test fixtures as genuine research.
- Include automated tests or executable verification for each author commit and run the relevant checks locally. Use topic branches and ordinary pushes. All changes to the default branch go through reviewed PRs with the required lint and PostgreSQL test checks from the implementation plan. Force pushes are prohibited. Preserve coverage and acceptance gates when modifying tests or CI.
- Maintain clear setup/run/test/build docs and `.env.example` (placeholders only); Docker Compose or equivalent simple reproducible deployment. Test APK on actual Android against reachable backend. No irreversible actions or changes outside authorized repo scope; ask only for significant decisions (e.g. paid provider credential, deployment access, product scope change) when genuinely blocked.
- Do not silently expand MVP, change stack or lower acceptance bar. Product owner decides scope; you own sensible reversible implementation details. If an assumption matters, document it and explain tradeoffs. Prefer a working end-to-end product over extra UI polish.

## Definition of done

Reference P01–P14 and A01–A12 in `PRODUCT_SPEC.md`. All mandatory behaviors implemented, verified with documented results or a user-approved exception; deployable server and installable APK; real AI/STT smoke test; persistent correct user data and feedback loop; reproducible documented demo; known limitations transparent. A real pilot with students is separate from engineering completion and must never be fabricated.
