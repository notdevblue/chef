---
name: adapter-init
description: "Create or reconcile mission adapter.json/adapter.md from project evidence; ask where slots belong. Never invent configuration."
---

# Claude adapter-init

Read the [shared procedure](../../shared/skills/adapter-init.md). This file is the Claude difference.

`<plugin-root>` is two directories above this skill. Local adapters are `<project>/.claude/orchestrator/`. The registry is `HAN_ADAPTERS_DIR`, then the plugin `adapters_dir`. See [adapter discovery](../mission/references/adapter-schema.md). Use `chef:researcher` when it is registered, and report it when it is not. The first slot is `/chef:slots create`.
