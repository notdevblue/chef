---
name: chef-slots
description: "Manage concurrent mission workspaces and sessions: inspect, create, refresh, resume and remove. Requires slots configuration; the dashboard works without slots."
---

# Grok slots

Read the entire [shared procedure](../../../shared/skills/slots.md) first; it owns common workflow, approvals and evidence. This file defines Grok differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path. Verify `.grok-plugin/plugin.json`; otherwise read the active chef path from `grok inspect --json`.

Follow [Grok adapter discovery](../../../skills/mission/references/adapter-schema.md); use runtimes.grok.slots.beforeRun. Show create/refresh --dry-run criteria and refusals, then execute after approval. Local-change flags require approval for that handling.
New missions require empty ready slots. An existing Grok session in a registered slot uses chef-run there. On request, run --runtime grok opens a separate configured terminal (default Windows Terminal/POSIX foreground; GUI/tmux require slots.terminal); preserve readiness/ownership checks. Claude omits --runtime; Codex is an explicit user choice via its own slots.py. Dashboard is read-only; do not enter answers/approvals there.
Inject answers only through:

```text
chef slots --runtime grok --project "<main>" inject <name> --file <answer.txt> [--session <id>] [--wait]
```

Supports --text or --file, --session (default ACTIVE.session), --wait/--timeout/--poll and --dry-run. Target cwd must equal the slot. Injection requires turn_completed, no unfinished calls, running children/background jobs or pending will_wake turns, checked in updates.jsonl/events.jsonl/subagents metadata; otherwise exit 3. --wait defaults to 1800 seconds. Steer mode makes active-turn injection unsafe.
A live leader receives ACP input visible in its TUI. Without a leader the script uses headless resume, refusing any already open TUI. Success means a new turn was recorded; the sender runs in background until completion, logging under `<stateDir>/slots/inject/`. Never manually invoke grok -r -p.
Grok run/resume uses --leader and ~/.grok/leader-<project>-<name>.sock, recording `<stateDir>/slots/<name>-grok-leader.json`. The TUI creates its persistent leader; old non-leader sessions gain visible injection after run --resume.
