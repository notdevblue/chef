---
name: chef-adapter-init
description: "Create or reconcile mission adapter.json/adapter.md from project evidence; ask where slots belong. Never invent configuration."
---

# Codex adapter-init

Read the [shared procedure](../../../shared/skills/adapter-init.md). This file is the Codex difference.

`<plugin-root>` is three directories above this skill. Local adapters are `<project>/.codex/orchestrator/`. The registry is the shared discovery order in [adapter discovery](../../../skills/mission/references/adapter-schema.md). Keep Codex preparation in `runtimes.codex`. Register missing roles with `config register-native --runtime codex` and check them with `config show --runtime codex`. The first slot is `$chef:chef-slots create`. See [Codex roles](../chef-mission/references/codex-roles.md).
