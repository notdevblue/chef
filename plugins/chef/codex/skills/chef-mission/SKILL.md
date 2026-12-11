---
name: chef-mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use direct work for small one- or two-file changes."
---

# Codex mission

Read the entire [shared procedure](../../../shared/skills/mission.md) first; it owns common workflow, approvals and evidence. This file defines Codex differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path.

Run shared `chef …` as `python "<plugin-root>/chef_cli.py" …`; project commands use `--runtime codex`. Dispatch omits it because host hooks supply runtime/session.
Call the Codex spawn tool when `workers.roles.<role>.codex.enabled` is not false and model/effort match the role file. `chef dispatch <unit> --role <role>` is only for another runtime, a model/effort mismatch, or an account switch. `--mode native` runs that dispatch as a managed worker on the host runtime and its current login. `rolePolicy.noDelegation` does not choose either. Follow the [worker contract](../../../skills/mission/references/cross-runtime-workers.md); do not assemble request/result JSON, session/request IDs, tool lists or native pre/post registration. Dispatch handles service/account selection and external collection; do not duplicate native and external work or manually select another runtime when a candidate is unavailable.
Read [Codex roles](references/codex-roles.md), use available spawn/collect/follow-up tools, and never pass unregistered role names or paste role prompts as replacements. Inspect actual registration and `config show --runtime codex` for model/effort/inheritance.
rolePolicy (runtimes.codex overrides top level) applies only to skill dispatch: default model:"definition", noDelegation:false. Report that registered role models still apply under model:"inherit". For noDelegation:true, tell dev-medium-family workers not to spawn children and to return split proposals with units/files/contracts; this is a brief instruction, not enforced tool blocking. The coordinator dispatches returned splits.
Apply [OS/runtime merges](../../../skills/mission/references/adapter-schema.md#merge-order). Hooks must be enabled and trusted in /hooks. Write neither project nor mission files until transition CLI success and ACTIVE ownership are confirmed. Read project AGENTS.md and actual installed Codex skills; missing required PoC/review/Unity tools means stop with the stage unknown.
Paths: `<p4-wrapper>` = `<plugin-root>/codex/skills/chef-mission/scripts/p4c.py`; `<distill-skill>` = `<plugin-root>/codex/skills/chef-distill/SKILL.md`. Use $chef:chef-slots and $chef:chef-adapter-init; follow [adapter discovery](references/adapter-schema.md).
Checks must cover changed paths/contracts without replacing global failure gates with weaker targets. Each selector needs resolution and actual semantic execution evidence from a run listing/project execution contract; catalog matches or positive totals alone are insufficient, especially class/parameterized selections. Missing linkage is unknown; use results[].equals/positive where the project records scope.
Fresh deep/escalated reviews use roles.review (chef:code-reviewer); narrow fixes and eligible small documents use roles.reviewSmall (chef:reviewer-small), with a previous-version diff or usage-policy baseline.
