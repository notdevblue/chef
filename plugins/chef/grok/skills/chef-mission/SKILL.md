---
name: chef-mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use direct work for small one- or two-file changes. S runs directly; M/L coordinate."
---

# Grok mission

Read the entire [shared procedure](../../../shared/skills/mission.md) first; it owns common workflow, approvals and evidence. This file defines Grok differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path. Verify `.grok-plugin/plugin.json`; otherwise read the active chef path from `grok inspect --json`.

Run shared `chef …` as `python "<plugin-root>/chef_cli.py" …`; project commands use `--runtime grok`. Dispatch omits it because host hooks supply runtime/session.
Call `spawn_subagent` when `workers.roles.<role>.grok.enabled` is not false and model/effort match the role file. `chef dispatch <unit> --role <role>` is only for another runtime, a model/effort mismatch, or an account switch. `--mode native` runs that dispatch as a managed worker on the host runtime and its current login. `rolePolicy.noDelegation` does not choose either. Follow the [worker contract](../../../skills/mission/references/cross-runtime-workers.md); do not assemble request/result JSON, session/request IDs, tool lists or native pre/post registration. Dispatch handles service/account selection and external collection; do not duplicate native and external work or manually select another runtime when a candidate is unavailable.
Canonical references/scripts live under `<plugin-root>/skills/mission/`. [Grok adapter discovery](../../../skills/mission/references/adapter-schema.md) uses .grok, .claude, .codex orchestrator directories, then HAN_ADAPTERS_DIR and source checkout adapters/. Merge adapter → adapter.runtimes.grok → local → local.runtimes.grok; do not bypass invalid configured paths.
`<p4-wrapper>` = `<plugin-root>/grok/skills/chef-mission/scripts/p4c.py`; use it for p4 writes when guard.p4Client.require is enabled. It passes runtime="grok". `<distill-skill>` = `<plugin-root>/grok/skills/chef-distill/SKILL.md`; use chef-slots and chef-adapter-init. Call common scripts at their actual canonical paths.
[Grok roles](references/grok-roles.md) govern native tools, inherited selected Grok 4.7 model, fixed role effort, depth 1 and review routing; do not change coordinator effort. Missing role tools remove that candidate. Inspect actual installed project skills/Unity connections; missing ones leave stages unknown. Do not apply Claude JSONL usage aggregation to Grok logs; record actual model/effort evidence and limits.
For M/L, coordinate and delegate project changes; S uses chef-run directly unless explicitly requested as a mission (`init --tier S --force-tier`) with separation retained. Verify actual session ID, open/resume success, and ACTIVE mission/session/runtime=grok.
