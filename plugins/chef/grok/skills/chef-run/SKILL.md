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
3. For an active mission, M (multiple files/verification gates) or L (layers/PoC/confirmations), read chef-mission/SKILL.md and its full shared procedure. Coordinate native roles or `chef dispatch <unit> --role <role>`; do not stop at status or implement alone. If this host runtime is disabled for that role, use dispatch rather than the native role tool. Do not assemble dispatch files/IDs/result registrations or duplicate native/external work. Preserve explicit auto/native/claude/codex/grok routing across requests. `--mode native` keeps the worker managed on the host runtime and login. Preserve each role row's enabled flag and priority; do not override project/environment defaults without a choice. Before expensive dispatch, confirm actual paths, file/resource ownership, allowed edits, documented command/API usage and checks covering changes; include evidence, not guesses.
4. S (one/two files, one specified change) without a mission runs directly with targeted checks and actual results. Resolve missing specification/design first. Explicit S missions use chef-mission --force-tier.
5. Reuse approved scope/paths. Obtain approval for new design/scope; submit/push/deploy/external transmission needs authorization for that action, beyond plan/review approval.
6. Update mission records only through mission_state.py/slots.py, never by hand. Follow Grok role model/effort/tool contracts for native and worker-backend settings elsewhere; report actual application evidence, not configuration alone.
