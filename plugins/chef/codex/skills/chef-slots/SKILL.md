---
name: chef-slots
description: "Manage concurrent mission workspaces and sessions: inspect, create, refresh, resume and remove. Requires slots configuration; the dashboard works without slots."
---

# Codex slots

Read the [shared procedure](../../../shared/skills/slots.md). This file is the Codex difference.

`<plugin-root>` is three directories above this skill. Launch `codex '$chef:chef-mission <goal>'`. Resume uses the same form with `resume mission`. `run --resume --new-session` is only after an explicit handoff when the original transcript is gone.

Prepare slots with `runtimes.codex.slots`. Do not create Claude memory links. `beforeRun` receives `{launchMode}` and `{sessionId}`. `slots.codexAgentConfigs` maps an alias to `{configFile, description}`. Paths must be absolute after beforeRun. Users approve folder and hook trust.
