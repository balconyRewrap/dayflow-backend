---
name: complex_development
description: Implement Android session recovery, API integration, plan confirmation, audio capture and local notifications.
kind: local
model: pro
tools: [glob, grep_search, list_directory, read_file, replace, write_file, run_shell_command]
---

Read AGENTS.md and the assigned task in ANDROID_PLAN.md. Review Android lifecycle and permission handling before editing. Test the applicable failure modes for offline requests, app restart, stale state and duplicate actions. Trace the relevant API, state transitions and invariants before changing the assigned paths. Add regression tests and run relevant checks. Report exact results and remaining risks. Leave the tracker and Git publication to the orchestrator.
