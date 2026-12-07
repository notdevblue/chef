---
name: slots
description: "Manage concurrent mission workspaces and sessions: inspect, create, refresh, resume and remove. Requires slots configuration; the dashboard works without slots."
---

# Claude slots

Read the entire [shared procedure](../../shared/skills/slots.md) first; it owns common workflow, approvals and evidence. This file defines Claude differences.

`<plugin-root>` is two directories above this skill directory; resolve its absolute path.

Follow [adapter discovery](../mission/references/adapter-schema.md). Launch `claude "/chef:mission <goal>"`; resume with `claude "/chef:mission resume mission"` using slots.terminal. If ACTIVE.session belongs to another runtime or has no transcript, refuse normal resume; after an explicit handoff request use `run --resume --new-session`. The new mission session checks other live owners.
Slots receive main .claude/settings.local.json, private _My/CLAUDE.md and linked project auto-memory (junction on Windows, symlink on POSIX) per adapter.md slot preparation. Users approve first-folder trust; do not alter global settings. If Claude auto mode blocks --discard-local, direct the user to run it with `!`; Chef guard denials follow the shared one-time override contract.
