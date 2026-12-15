# DayFlow backend API walkthrough

This walkthrough creates an isolated account at an `example.invalid` address and fictional course tasks. It exercises the public HTTP API; it does not seed the database or call an LLM/STT provider. The generated account and records remain in the database so persistence can also be checked after restarting the API process. Remove the demo account through the authenticated account deletion endpoint when finished, or use a disposable local database.

## Start the backend

Follow the local setup in [README.md](../README.md). With PostgreSQL ready and migrations applied, run the API in a separate terminal:

```sh
uv run --locked python backend/manage.py runserver 127.0.0.1:8000
curl --fail http://127.0.0.1:8000/readyz
```

Run the walkthrough:

```sh
python3 scripts/api_demo.py --base-url http://127.0.0.1:8000
```

For local HTTPS with a private development CA, pass its PEM bundle. Certificate verification remains enabled:

```sh
python3 scripts/api_demo.py --base-url https://localhost:8443 --ca-file ./dev-ca.pem
```

The script uses Python's standard library. It generates an unpredictable account email and password, signs in, keeps its access token in memory, and never prints credentials or response payloads. HTTP failures report only status and a generic API code. The run writes persistent demo data; run it against a disposable environment. It uses `Europe/Berlin` and schedules today, so run against a server whose accepted date window includes that local day.

The walkthrough records actuals using the self-report API with an explicitly supplied duration. That duration is user-reported, not measured elapsed time. The walkthrough does not claim to verify a live timed session, provider quality, audio transcription, or restart persistence by itself.

## What the walkthrough does

1. Creates a fictional account and obtains a JWT.
2. Captures two tasks, confirms today's free-time window, and records an energy check-in.
3. Creates a manual draft, selects a candidate, and confirms the plan through normal API routes.
4. Records a completed study session as self-reported actuals against the first planned block.
5. Reads the current plan and briefing DTO, then proposes and confirms a manual replan for the remaining task. The previously executed allocation is preserved by backend rules.
6. Optionally checks provider-unavailable behavior using `--expect-provider-disabled`.

## Provider-disabled fallback

The normal walkthrough proves that task capture, manual planning, confirmation, execution feedback and replanning use the backend when no provider is contacted. To additionally assert the LLM unavailable response, use a server where **both** `DAYFLOW_LLM_API_KEY` and `OPENAI_API_KEY` are unset:

```sh
python3 scripts/api_demo.py --base-url http://127.0.0.1:8000 --expect-provider-disabled
```

This explicit opt-in sets `provider_processing_acknowledged` on the throwaway demo account, then calls `POST /api/v1/plans/generate` and requires HTTP 503. Do not use the flag against a server with provider credentials: the script cannot inspect the server's environment, and a configured provider may be contacted. If the provider is enabled, run the normal manual walkthrough instead. The expected 503 confirms the failure response; successful manual routes in the same run demonstrate the manual path remains available.

## Optional live LLM and STT checks

Live provider checks are separate from the deterministic/manual walkthrough. They can incur cost and send the supplied fictional context/audio to the configured provider. Run them only in an authorized environment with expendable data, an acknowledged processing preference, bounded spend and the required credentials configured server-side. Never put keys in command arguments, this repository, or client requests. Record the deployed commit, configured model IDs, scenario, result and latency in the release/development evidence; do not record private prompts or audio.

For LLM generation, prepare the fictional account with tasks, availability and check-in, explicitly acknowledge external processing, then submit the current `planning_revision` to `POST /api/v1/plans/generate`. Review the returned candidate and verified deferrals, then confirm only through `POST /api/v1/proposals/{id}/confirm`. Repeat with low energy and constrained capacity, and test `/api/v1/plans/replan` after execution feedback. An HTTP success alone does not establish schedule quality: inspect constraints, unchanged deadlines, preserved executed work, and honest infeasibility/deferral behavior.

For STT, use a real, prerecorded fictional voice request (WAV or M4A/AAC, at most 25 MiB and 300 seconds) with `POST /api/v1/assistant/transcribe` as multipart field `audio`. Check the returned transcript against the audio, edit/type the request as needed, and submit it via the assistant message API. Do not describe a text fixture as live STT evidence. Audio/transcript paths are intentionally not embedded in this demo script.

## OpenAPI artifact and validation

Export the schema from the running checkout and validate it with the repository's locked dependencies:

```sh
uv run --locked python backend/manage.py spectacular --file /tmp/dayflow-openapi.yaml --validate
```

The schema is also served at `/api/v1/schema`. Keep the generated artifact associated with the commit/release evidence; generation alone is not evidence that every operation is exercised by this walkthrough.

## A01–A11 coverage map

This script is a reproducible API walkthrough, not complete acceptance evidence for these scenarios. `Partial` means the script touches a relevant public API path; the remaining behaviors need their dedicated tests or live checks.

| Scenario | Walkthrough coverage | Still requires separate evidence |
|---|---|---|
| A01 | Partial: account-scoped task capture and authenticated reads/writes. | Two-account isolation, restart persistence and task lifecycle assertions. |
| A02 | Partial: availability/check-in and manual proposal. | Low-energy real LLM behavior, capacity, verified deferrals and live provider result. |
| A03 | None: no audio/transcription request. | Real prerecorded audio, edited/typed transcript and unchanged authoritative state before confirmation. |
| A04 | None: no deadline-risk fixture. | Known shortfall, feasible alternative or honest infeasibility, unchanged deadlines. |
| A05 | None: the run uses a retrospective self-report, not pause/resume or a timed measured session. | Pause/resume, early finish, persisted original/actual values and reminder cancellation inputs. |
| A06 | Partial: records completed work and confirms a manual replan while preserving the executed allocation. | Need-more-time behavior, stored facts and a provider-backed verified diff. |
| A07 | None: the demo does not simulate missing feedback or deadline passage. | Unknown outcome remains unknown; actual time, overdue and late-block facts stay independent. |
| A08 | None: no comparable learning fixture is prepared. | Labeled comparable evidence, bounded provider context, explanation and estimate override. |
| A09 | Partial: reads briefing data and demonstrates manual planning. | Preference/reminder scenarios, energy update and explicit AI generation behavior. |
| A10 | Partial: manual controls work independently of the provider. | Provider failure, bounded repair/retry and proof the active plan remains unchanged. |
| A11 | Partial: selects and confirms one candidate. | Multiple candidate validation, edit/lock/rejection and stale confirmation cases. |

## Reporting results

Record only observed results. Distinguish local deterministic/manual API success from the optional provider checks and deployment checks. If credentials, provider access, HTTPS or a separate acceptance fixture are unavailable, mark that evidence pending rather than inferring success from this walkthrough.
