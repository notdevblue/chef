---
name: chef-run
description: "Execute or resume Grok project work. Handle S directly; coordinate M/L through chef-mission. Use chef-status for read-only queries."
---

# chef-run

Resolve `<plugin-root>` three directories above this skill and verify .grok-plugin/plugin.json, or inspect the active chef path with `grok inspect --json`. Bots without CLI access may use configured HAN_REPO/plugins/chef.

Read project AGENTS.md/CLAUDE.md, .claude/rules/ and linked workflow/domain rules. Global rules live in ~/.grok/rules/; verify actual loading with grok inspect, without copying rules here. Follow the [review contract](../chef-mission/references/grok-roles.md#review).
Run in the current main/registered-slot root; use chef-mission-brief only to wake a bot in another root, never to hand work back to yourself.

1. For explicit mission start/resume, invoke the entry CLI from chef-mission/SKILL.md first; registration may prepare an adapter or route to a slot. After continue, resolve the main/registered-slot root; ask if neither is known, never invent paths.
2. Inspect `chef grok-state snapshot --project "<root>"` and `chef mission active --runtime grok --project "<root>"`; invent no mission IDs/stages/goals.
3. For an active mission, or for M/L work, read chef-mission and its shared procedure and dispatch from there. Keep an explicit runtime choice. `--mode native` stays on the host runtime and login. Role `enabled` and `priority` come from config. Confirm paths, ownership, and checks before a large dispatch.
4. S (one/two files, one specified change) without a mission runs directly with targeted checks and actual results. Resolve missing specification/design first. Explicit S missions use chef-mission --force-tier.
5. Reuse approved scope/paths. Obtain approval for new design/scope; submit/push/deploy/external transmission needs authorization for that action, beyond plan/review approval.
6. Update mission records through mission_state.py and slots.py. Report the model and effort the child actually ran.
