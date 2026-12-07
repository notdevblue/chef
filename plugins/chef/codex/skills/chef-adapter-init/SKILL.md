---
name: chef-adapter-init
description: "Create or reconcile mission adapter.json/adapter.md from project evidence; ask where slots belong. Never invent configuration."
---

# Codex adapter-init

Read the entire [shared procedure](../../../shared/skills/adapter-init.md) first; it owns common workflow, approvals and evidence. This file defines Codex differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path.

Local adapters: `<project>/.codex/orchestrator/`. Registry precedence: shell `HAN_ADAPTERS_DIR`, then `[shell_environment_policy.set].HAN_ADAPTERS_DIR` in `<CODEX_HOME>/config.toml` (default ~/.codex), then checkout adapters/ for direct source execution. Do not invent keys.
Follow the [adapter contract](../chef-mission/references/adapter-schema.md) and [Codex roles](../chef-mission/references/codex-roles.md). Keep Codex roles/preparation in `runtimes.codex`; do not apply Claude memory/settings preparation. Missing research registration must be reported, never replaced by another agent or a pasted role prompt. Register with `config register-native --runtime codex`, verify role arguments in a new session and model/effort with `config show --runtime codex`. Default verify: `chef:verifier`; first slot: `$chef:chef-slots create`.
