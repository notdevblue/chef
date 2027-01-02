---
name: chef-adapter-init
description: "Create or reconcile mission adapter.json/adapter.md from project evidence; ask where slots belong. Never invent configuration."
---

# Grok adapter-init

Read the [shared procedure](../../../shared/skills/adapter-init.md). This file is the Grok difference.

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. Local adapters are `<project>/.grok/orchestrator/`. The registry is the shared discovery order in [adapter discovery](../../../skills/mission/references/adapter-schema.md). See [Grok roles](../chef-mission/references/grok-roles.md). The first slot uses chef-slots.
