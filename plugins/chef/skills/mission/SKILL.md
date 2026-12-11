---
name: mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use direct work for small one- or two-file changes."
---

# Claude mission

Read the entire [shared procedure](../../shared/skills/mission.md) first; it owns common workflow, approvals and evidence. This file defines Claude differences.

`<plugin-root>` is two directories above this skill directory; resolve its absolute path.

Run shared `chef …` as `python "<plugin-root>/chef_cli.py" …`; project commands use `--runtime claude`. Dispatch omits it because host hooks supply runtime/session.
Call the Agent tool when `workers.roles.<role>.claude.enabled` is not false and model/effort match the role file. `chef dispatch <unit> --role <role>` is only for another runtime, a model/effort mismatch, or an account switch. `--mode native` runs that dispatch as a managed worker on the host runtime and its current login. `rolePolicy.noDelegation` does not choose either. Follow the [worker contract](references/cross-runtime-workers.md); do not assemble request/result JSON, session/request IDs, tool lists or native pre/post registration. Dispatch handles service/account selection and external collection; do not duplicate native and external work or manually select another runtime when a candidate is unavailable.
Paths: `<p4-wrapper>` = `<plugin-root>/skills/mission/scripts/p4c.py`; `<distill-skill>` = `<plugin-root>/skills/distill/SKILL.md`. Use /chef:slots and /chef:adapter-init; CLAUDE_PLUGIN_ROOT may resolve the plugin root. Follow [adapter discovery](references/adapter-schema.md).
Registered roles: roles.verify → chef:verifier, roles.review → chef:code-reviewer, roles.reviewSmall → chef:reviewer-small; audit uses roles.audit or roles.review. Global ~/.chef/config.json owns model/effort; inspect values/sources with `chef config show --runtime claude`. Native uses actually registered settings; if stale, use dispatch rather than manual overrides, project model headers or rolePolicy.model. Keep `rolePolicy.noDelegation: true` as a no-delegation brief line only.
Use fresh, non-fork reviews: initial deep review/audit uses review; narrow follow-ups and eligible meaning-preserving documents use reviewSmall. If the project requires the deep role, retain it with --stage followup; evidence-based escalation uses --stage escalated. Default is initial, or followup when a bound prior review exists. Never select a model/role to bypass the contract.
Editors/reviewers expose role-specific builtin tools. Verifiers inherit MCP and discover only required tools with ToolSearch. Missing MCP inheritance/search is a verification gap; host-only MCP may prevent external dispatch. Tool reduction savings require measurement. Follow [Claude usage](references/claude-usage.md).
For anticipated 5–60 minute gaps between request starts in a continuing author/fix or verification job, choose the matching dev-small-long, dev-medium-long or verifier-long at first dispatch. Generated profiles preserve role settings except experimental.cacheTtl:1h; do not substitute adapter-custom roles or change global subagentPromptCacheTtl. Use defaults for quick/continuous jobs. Requires Claude Code ≥2.1.248; compare promptCacheRequested and usage.cache_creation plus resumed reads/writes and quality before claiming savings/effective TTL. Other runtimes get no cache setting.
