---
name: adapter-init
description: "Create or reconcile mission adapter.json/adapter.md from project evidence; ask where slots belong. Never invent configuration."
---

# Claude adapter-init

Read the entire [shared procedure](../../shared/skills/adapter-init.md) first; it owns common workflow, approvals and evidence. This file defines Claude differences.

`<plugin-root>` is two directories above this skill directory; resolve its absolute path.

Use `HAN_ADAPTERS_DIR`; SessionStart injects plugin `adapters_dir` into Bash. If the selected registry is unset, configure its path using installation guidance. Local adapters: `<project>/.claude/orchestrator/`; follow [adapter discovery](../mission/references/adapter-schema.md).
Use registered `chef:researcher`, or report its absence without substitution. Default verify role: `chef:verifier`; models/tools follow actual agents/*.md and the mission runtime contract. Create the first slot with `/chef:slots create`.
