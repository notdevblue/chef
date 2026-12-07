---
name: chef-adapter-init
description: "Create or reconcile mission adapter.json/adapter.md from project evidence; ask where slots belong. Never invent configuration."
---

# Grok adapter-init

Read the entire [shared procedure](../../../shared/skills/adapter-init.md) first; it owns common workflow, approvals and evidence. This file defines Grok differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path. Verify `.grok-plugin/plugin.json`; otherwise read the active chef path from `grok inspect --json`.

Local adapters: `<project>/.grok/orchestrator/`; registry: `HAN_ADAPTERS_DIR`, without Claude pluginConfigs injection. If unset, ask whether to use `HAN_REPO/adapters`; do not guess/create folders. Follow [adapter discovery](../../../skills/mission/references/adapter-schema.md) and [Grok roles](../chef-mission/references/grok-roles.md). First slot: `chef-slots`.
