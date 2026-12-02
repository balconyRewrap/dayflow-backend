# DayFlow — Product Specification

**Version:** 1.0 · MVP baseline · 2026-12-02
**Audience:** Product owner, Codex, development team
**Status:** Agreed scope; detailed behavior below establishes proposed defaults where not previously specified. Change scope only with product-owner approval.

Read alongside `TECHNICAL_SPEC.md` and `AGENTS.md`. This document defines what the product must do, not implementation tickets.

## 1. Product and purpose

DayFlow is an Android-first, AI-powered, energy-aware study planner. It helps university students plan and execute their **study workload** around available time, deadlines, subjective mental energy and the actual time needed to finish similar tasks. It learns from reported outcomes by supplying a compact personal history to the LLM on later planning requests. It is not a medical, health-monitoring or general life-planning product.

**Value proposition:** Create realistic study schedules based on available time, mental energy and actual study performance.

**Proposed USP (hypothesis, not a proven market advantage):** A conversational study planner that adapts to a student's cognitive capacity and execution history, with user-controlled decisions and clear explanations.

**Tagline:** Plan your energy, not just your time.

**Target user:** University students, especially those balancing studies with classes, part-time work and other commitments. The earlier exploratory questionnaire (9 respondents, 8 students; non-representative) suggested disruptions and concerns about losing manual control. It does not validate the updated energy/AI hypothesis. Test the updated MVP with students.

**Product hypothesis:** Students find an energy-aware, adaptive study plan more realistic and useful than planning only by available time. Natural-language and voice input should reduce the effort required to create and change plans.

## 2. Scope and priorities

All MUST requirements below are part of the MVP. Examples are illustrative, not hardcoded product content. Recommended defaults are reversible design choices.

| ID | Capability | Priority |
|---|---|---|
| P01 | User accounts, private persisted study data | MUST |
| P02 | Study task management, deadline, estimate, priority, cognitive load | MUST |
| P03 | Date-specific availability and subjective energy check-in | MUST |
| P04 | LLM-generated daily schedule, with backend verification | MUST |
| P05 | Preview, manual edit, explicit confirmation | MUST |
| P06 | Conversational assistant: text and recorded voice (STT) | MUST |
| P07 | Report execution progress, actual durations, completion and delays | MUST |
| P08 | Progress notifications at about 30-minute intervals during study and at planned block end | MUST |
| P09 | Adaptive rescheduling of remaining work | MUST |
| P10 | Personal history, compact learning summary injected into future LLM requests | MUST |
| P11 | Alternatives when current constraints conflict | MUST |
| P12 | Deadline risk warnings | MUST |
| P13 | Morning briefing | MUST |
| P14 | Brief explanation of how history affected a proposal | MUST; inline, no analytics dashboard |

### Explicitly out of scope

- Web frontend; iOS release or app-store publication; native Android-only Kotlin rewrite.
- Planning work shifts, sports, nutrition, health, household tasks or all aspects of life. Classes and other commitments can be represented only as unavailable time, not managed as separate activity domains.
- Wearable/health data, biometric profile (height, weight, age), sleep or medical recommendations, objective energy prediction, health integrations.
- Autonomous semantic decomposition into subtasks, a dedicated Pomodoro/focus-timer screen, full analytics dashboards, gamification, social/collaboration features, external calendar/Moodle integrations, subscription/payments, advanced push infrastructure.
- Real-time duplex voice conversations, text-to-speech, custom model training/fine-tuning, embeddings, vector database, RAG, a bespoke optimization solver, background agents that silently change plans.
- A complex weekly planner: a lightweight future availability view is permitted solely to support deadlines and future task placement/risk estimates.

## 3. Product principles

1. Time availability and ability to sustain demanding work are separate. A free slot is not automatically a good study slot.
2. Mental energy is **self-reported**, not a physiological measurement. Cognitive load labels are subjective and editable.
3. The LLM proposes; DayFlow validates; the user decides. No silent creation, deletion, schedule replacement or change to deadlines.
4. A plan may leave tasks unallocated. Never pretend that all work fits when it does not.
5. Missing progress feedback means unknown, not failure. Late completion of a scheduled block is distinct from missing an academic deadline.
6. Personal history must be relevant, based on actual reported data, and explained without claiming scientific accuracy or model training.
7. Fast everyday interactions: a student can add a task, record progress, or confirm a plan in a few taps. All indispensable workflows must remain usable with typed input and manual editing when external AI or microphone access fails.

## 4. Data users enter

### Study tasks (P02)

Create, view, update, archive and mark tasks completed. A form and natural-language assistant are both available. Required: title, estimated study duration in minutes, priority (low/normal/high), cognitive load (low/medium/high). Deadline is optional (date + time); allow no deadline. Optional description, course/subject and study activity type (e.g. programming, problem-solving, reading, writing, review, other) support context and comparable history. Default type is Other. LLM may suggest fields, but missing estimates/deadlines that matter to the plan must be clarified or explicitly confirmed as assumptions. No fabricated deadlines. The user can distinguish a fully finished task from a partially completed session.

Original student estimate is retained separately from any AI-suggested allocation; changes to task attributes require confirmation. Remaining work is an editable estimate, not inferred solely from elapsed time. Completed tasks are excluded from future proposals unless explicitly reopened. Archived tasks are excluded; historical sessions are retained unless the user deletes their history.

A long task may be allocated across simple time blocks only with user permission (allow splitting; default on, editable). This is not semantic subtask generation. A task may also remain partly or wholly unscheduled, with a reason and a remaining estimate.

### Daily availability and energy (P03)

For each date, user specifies available study windows and can add unavailable blocks for class, work, travel, etc. Availability is explicit and editable; time outside confirmed windows is not schedulable. Overlapping availability inputs are normalized. Set user timezone (device timezone by default, stored explicitly). Future availability can optionally be entered for the upcoming 7 days; unprovided dates are unknown, not zero or free.

Daily check-in: Low / Normal / High energy plus optional comment. Ask the user to confirm an editable high-focus budget in minutes. Proposed starting defaults: 60 / 120 / 180 minutes respectively. These are adjustable product heuristics, not scientific claims about cognitive limits. The budget governs total planned high-load study for the day (including completed/in-progress high-load time when replanning). Medium/low tasks still require realistic time and breaks. The user can change check-in/budget during the day; if changes make the current plan inconsistent, offer a new proposal. Never silently raise a chosen budget to meet a deadline.

## 5. Main user flows and functional behavior

### 5.1 First use / regular day

- Sign in or create an account. Show a short explanation of energy input, why history is used, and that AI generates proposals. Ask for notifications/microphone permissions only when needed; denial does not block the manual experience.
- Add study tasks or ask the assistant to create them. Set available windows and check-in for today.
- Request a daily plan. The backend builds context from current data, passes it to the LLM, validates returned schedule and explanation, and displays a draft. It includes ordered study blocks, intentional breaks, total study time, high-focus usage, unscheduled work, any deadline risks and a concise explanation.
- Review, edit, confirm or reject. Only a confirmed plan becomes active. If there is a conflict, the user sees the unmet constraint and can choose a valid alternative, change availability/budget, or postpone work.
- Work through the plan. Track sessions, answer optional progress checks, mark individual tasks completed or incomplete, and request changes when circumstances change. Next plans use execution history.

### 5.2 Daily planning and alternatives (P04, P05, P11)

Today is the primary planning horizon. The assistant may suggest an available future date or a need for more time, but must not claim a future block was booked when availability is unknown or the user has not confirmed it. The MVP supports confirmed daily plans on individual dates, a simple upcoming deadline list, and a lightweight future availability input (not a full weekly calendar).

A generated plan contains study blocks with task references, start/end timestamps, estimated load, optional scheduled breaks, unallocated tasks/remaining minutes and explanations. Rules: no overlaps; fit available time; honor locked/active/completed blocks; do not silently alter stored tasks, deadlines, budgets or past history; respect chosen high-focus budget; no consecutive high-load sessions without at least a 10-minute rest interval (a proposed editable planning heuristic); explicitly account for remaining work and deadline risk. The system should prefer reasonable breaks even between other tasks. User may choose to modify an editable rule explicitly, then replan. Constraints cannot be overridden invisibly by the LLM or an alternative.

When a meaningful tradeoff exists, offer up to two distinct **valid** proposals, e.g. Deadline First vs Balanced Day. Both must honor hard constraints; they differ in how available time and workload are allocated. Show study time, amount of high-load work, tasks that fit, deferrals and deadline risks for each. If no valid alternative can resolve the conflict, explain infeasibility and ask what the user wants changed. Never present an invalid schedule as a legitimate alternative. Avoid multiple variants when a single good plan fits.

Manual control: edit start/end or move a block through a simple form; lock an accepted future block so replanning preserves it; validate resulting plan before saving. No drag-and-drop requirement. Rejecting a proposal leaves prior data and confirmed plan unchanged.

### 5.3 AI assistant and speech (P06)

The assistant is a planning-specific conversation, not an unrestricted general-purpose chat product. It can add/edit tasks, set availability or energy, create and adjust plans, explain tradeoffs and ask clarifying questions. Examples:

- "I have a programming assignment due tomorrow, about 90 minutes, and I'm exhausted. Plan around my lecture at 14:00."
- "Move the reading to tomorrow; I need another half hour for math."
- "Why has programming been allocated 90 minutes when I estimated an hour?"

Text input is always supported. Voice: tap microphone, record a short message, stop and transcribe via an external STT API. Show editable transcription, then submit it as an ordinary assistant message. Provide recording/cancel/retry and plain-text fallback. No live streaming or audio replies. For ambiguous references, missing dates or material changes, ask a clarifying question rather than guess. The assistant may produce a proposal containing related task edits and a schedule preview together; the user confirms changes explicitly. If a valid schedule cannot be produced, keep existing data.

The assistant should reference the current user data, current plan and relevant recent messages; it must not access another user's data or perform arbitrary actions. Use plain, non-judgmental explanations. App UI defaults to English (reasonable for the course/demo); support plain text input and transcription in languages supported by the selected provider without promising translation/localization.

### 5.4 Execution and check-ins (P07, P08)

Use a simple per-task/block interaction: Start, Pause/Resume, Finish or report incomplete. No dedicated focus timer UI. Store planned block start/end and allocated minutes separately from actual session start/end and active minutes excluding pauses. Where user reports after the fact, accept an explicitly entered approximate duration, flagged as self-report. Do not infer active work merely because a scheduled interval passed.

Schedule optional local progress notifications approximately every 30 minutes while a study block is scheduled, plus a check near its planned end (deduplicate nearby reminders). If the user has initiated a session, reminders follow actual work/progress as appropriate. For short blocks the end reminder alone is enough. Never poll all day or interrupt confirmed breaks/inactive periods. Suggested actions: Completed, On track, Need more time; opening the app gives Not started, Need a break, Harder than expected, energy change, skip/snooze, and an optional remaining-time estimate. On track records a check-in; no unnecessary LLM call. Completing/cancelling/rescheduling a session cancels/updates obsolete reminders. User can disable or adjust reminder cadence. Android delivery is best-effort, not a guaranteed exact alarm; notifications are not required for manual tracking.

When a user finishes early, store actual results and optionally offer rest or moving the next task. When overrun occurs, ask whether the user wants to extend and estimate additional work. When a block has ended with no report, mark outcome unknown/awaiting feedback; do not claim a task was skipped or completed. If the student did not start or ended incomplete, capture that explicitly. Distinguish completion outside planned block from academic deadline miss. If the task is not recorded complete by its deadline, show an overdue/unconfirmed status; only claim actual missed submission if reported. Explicit progress reports update actual history; they do not silently apply a new schedule.

### 5.5 Adaptive replanning (P09)

On an explicit change (energy, availability, completion, extra time, new task, conversation request), update the relevant verified execution facts/preferences and offer replan. Keep past/completed blocks and in-progress session data unchanged, preserve locked future blocks, plan only remaining flexible work. Show a concise diff (moved/extended/removed or unallocated) and any new risks. Confirm before replacing the active plan. The assistant may combine a request for replan with confirmed user-reported progress, but must not equate reported elapsed time with completion.

### 5.6 Personal adaptation (P10, P14)

Persist per-session actual active minutes, initial estimate and planned allocation, completion outcome, self-reported load/energy when available, category/subject, time of day, and reason for deviation if volunteered. Use a compact per-user summary of recent, comparable completed tasks (not raw transcripts or full history). At least several comparable trustworthy samples are required before treating a pattern as useful; small samples are explicitly low-confidence. Exclude unknown outcomes, interrupted/incomplete durations and untrusted timing from duration-ratio learning. Do not interpret ignoring notifications as poor performance.

The summary, relevant recent feedback and new task estimates go to the LLM on plan/replan requests. The LLM may suggest a longer or shorter allocation, additional breaks or preferred time windows; it explains how a specific observed pattern affected the draft. The user can override estimates and preferences. Do not claim to measure mental energy or to train an LLM on the user. No separate Insights screen; show learning explanations inline with schedule changes and/or in the morning briefing. Provide a simple setting to clear learning history (without silently deleting tasks) and opt out of using history for planning, while still supporting basic planning.

### 5.7 Deadline risk (P12)

Distinguish overdue, at risk, and insufficient information. Use current time, unfinished work/estimates, deadlines, confirmed remaining study availability, locked commitments, and adjusted estimates only when supported/confirmed. Show warning if known available time cannot fit cumulative work due by a deadline; include the shortfall and affected tasks where calculable. 7-day look-ahead is sufficient for MVP; for dates outside known availability/horizon, show unknown rather than guarantee feasibility. Time-fit is a necessary but not sufficient condition given energy and other constraints. LLM can explain or suggest tradeoffs; numeric risk calculations must be verified by Python. The UI never asserts a calibrated probability of missing a deadline. User can resolve by adding available time, changing priorities, adjusting estimates, or deciding what to defer (without silently changing external due dates).

### 5.8 Morning briefing (P13)

At a configurable morning time, an optional local reminder invites the user to review today's study plan. Opening DayFlow: show remaining tasks/deadlines, today's available time, last confirmed plan if present, and invite the user to confirm/update energy. Generate or refresh the plan on explicit request with current context, then display top priorities, total study load, risks and a short personalized suggestion if supported. No server job or silent LLM call is required while the app is closed. Morning briefing is a compact section of Today, not an extra subsystem.

## 6. Screens and navigation

- **Today** (default landing): briefing/check-in entry; timeline; study/high-focus budget; deadline warnings; plan review, alternatives and replan; Start/Pause/Finish and progress actions; inline learning rationale.
- **Tasks**: task list by status/due date, simple add/edit form, task details and upcoming risks.
- **Availability / Check-in**: modal or screen from Today with date-specific windows, future availability, energy selection and editable high-focus budget.
- **AI Assistant**: conversation, editable transcript, microphone; clarification; proposals/diff and confirm/reject. Conventional task form remains available.
- **Settings / Account**: sign-in/out, timezone, reminder preferences, permission guidance, history opt-out/clear, account/data deletion pathway.

Navigation, layout and exact UI implementation are flexible. Use a consistent native mobile layout with readable typography, accessible labels, visible loading/error/empty states, and no fabricated graphs. No separate analytics or focus screen.

## 7. MVP acceptance scenarios (release-level; detail in technical spec)

| ID | Observable success criteria |
|---|---|
| A01 | A student creates a task manually, restarts the app, and sees it under the same account. Another account cannot access it. |
| A02 | Student sets available windows, Low energy and a chosen high-load budget; a real LLM produces a valid plan within all constraints with unallocated work explained when necessary. |
| A03 | Student says a natural-language request; real STT transcript is editable, then real LLM creates an actionable draft. Nothing mutates until confirmation. Typed fallback works. |
| A04 | An impossible workload produces explicit risk/shortfall and a feasible alternative or honest infeasibility; deadlines are not silently changed. |
| A05 | Student starts, pauses/resumes and completes a task early; actual active minutes and original estimate persist, obsolete notifications are cancelled. |
| A06 | At a planned check-in, student reports needing more time; execution facts persist; proposed replan preserves completed and locked blocks and only updates confirmed remaining work. |
| A07 | Unanswered reminder does not create fictitious actual duration/completion. Late block and overdue deadline are independently visible. |
| A08 | Seeded/demonstrated history with multiple completed comparable tasks results in a compact supplied summary and a visible explanation of supported estimate adjustment; student can override it. Test data is clearly labeled. |
| A09 | User opens morning reminder, sees overview and updates check-in before generating a plan. Permission denial does not break the manual flow. |
| A10 | Malformed/invalid or unavailable AI/STT output produces a retriable error or clarification without corrupting data; existing plan and manual controls remain usable. |
| A11 | Users can inspect and confirm/reject alternatives, edit blocks, lock future blocks, and invalidate stale proposals when source data changes. |
| A12 | Installable Android APK communicates with deployed backend and completes the main end-to-end demo on a real device. |

## 8. Suggested demo and validation

Use an English demonstration account with fictional tasks (e.g. programming, mathematics, reading). Set a low energy budget and constrained study windows. Show voice capture -> task proposal -> confirmation -> LLM schedule; demonstrate a remaining-time constraint/deadline warning and a valid alternative. Start a session, report early completion or overrun via manual/notification UI, show verified replan preserving prior work. Demonstrate a clearly labeled sample history of several completed study sessions so the audience can see the history-based adjustment. Show morning briefing. Do not simulate user research as genuine evidence; demo fixtures are separate from real test results. A demo may use a shorter notification test interval, labeled as demo mode.

Pilot with a small group of students after the functional build, preferably using their own study schedules. Compare time-only planning vs energy/history-aware planning where practicable. Collect qualitative feedback and simple measures: plan realism, time to create/adjust, manual corrections, completion/deferral, perceived value, notification burden, trust, and whether they would use it again. Keep study data voluntary. A small pilot is exploratory, not proof of effectiveness or a population estimate. Report failures and limitations honestly.

## 9. Definition of MVP done

The main loop (capture -> plan -> confirm -> execute -> report -> learn -> adapt) works with an installable Android build and real LLM + real STT integration. All P01-P14 capabilities and acceptance scenarios A01-A12 are met or deviations explicitly recorded and approved; no out-of-scope feature is required. The demo has reproducible sample data, the backend protects user data and validates AI proposals, and a new developer can run/test the project using documented setup. User testing and findings are recorded separately from implementation completion.
