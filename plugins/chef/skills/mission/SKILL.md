---
name: mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use direct work for small one- or two-file changes."
---

# Claude mission

Read the entire [shared procedure](../../shared/skills/mission.md) first; it owns common workflow, approvals and evidence. This file defines Claude differences.

`<plugin-root>` is two directories above this skill directory; resolve its absolute path.

Run shared `chef …` as `python "<plugin-root>/chef_cli.py" …`. `unit` and `decision` use the ACTIVE runtime; other project commands pass `--runtime claude`. Dispatch: [two commands](references/cross-runtime-workers.md). If the host role tool is refused, use those.
Paths: `<p4-wrapper>` = `<plugin-root>/skills/mission/scripts/p4c.py`; `<distill-skill>` = `<plugin-root>/skills/distill/SKILL.md`. Use /chef:slots and /chef:adapter-init; CLAUDE_PLUGIN_ROOT may resolve the plugin root. Follow [adapter discovery](references/adapter-schema.md).
Registered roles: roles.verify → chef:verifier, roles.review → chef:code-reviewer, roles.reviewSmall → chef:reviewer-small; audit uses roles.audit or roles.review. `chef config show --runtime claude` prints model, effort, and sources. Dispatch follows the shared procedure. `rolePolicy.noDelegation: true` is a brief line only.
Use fresh, non-fork reviews: initial deep review/audit uses review; narrow follow-ups and eligible meaning-preserving documents use reviewSmall. If the project requires the deep role, retain it with --stage followup; evidence-based escalation uses --stage escalated. Default is initial, or followup when a bound prior review exists.
Editors/reviewers expose role-specific builtin tools. Verifiers inherit MCP and discover only required tools with ToolSearch. Missing MCP inheritance/search is a verification gap; host-only MCP may prevent external dispatch. Tool reduction savings require measurement. Follow [Claude usage](references/claude-usage.md).
For a continuing author, fix, or verification job with 5–60 minute gaps between requests, choose the matching dev-small-long, dev-medium-long, or verifier-long at the first dispatch. Those profiles add `experimental.cacheTtl: 1h` and otherwise match the role. Quick or continuous jobs use the short profiles. Requires Claude Code ≥2.1.248. Compare cache reads before claiming a saving. Other runtimes have no cache setting.
