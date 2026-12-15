---
name: slots
description: "Manage concurrent mission workspaces and sessions: inspect, create, refresh, resume and remove. Requires slots configuration; the dashboard works without slots."
---

# Claude slots

Read the [shared procedure](../../shared/skills/slots.md). This file is the Claude difference.

`<plugin-root>` is two directories above this skill. Launch `claude "/chef:mission <goal>"` and resume with `claude "/chef:mission resume mission"`. If ACTIVE belongs to another runtime, `run --resume --new-session` is only after an explicit handoff. Slots receive the main Claude settings and memory links described in adapter.md. Users approve folder trust. If auto mode blocks `--discard-local`, the user runs that command with `!`.
