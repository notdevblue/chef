---
name: chef-doctor
description: "Diagnose installation, adapters, guards, ownership and versions. Only initialize or fill missing global config; leave other repairs and mission closure for approval."
---

# Grok doctor

Read the entire [shared procedure](../../../shared/skills/doctor.md) first; it owns common workflow, approvals and evidence. This file defines Grok differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path. Verify `.grok-plugin/plugin.json`; otherwise read the active chef path from `grok inspect --json`.

Bots without CLI inspection may use configured `HAN_REPO/plugins/chef`. Diagnose snapshot exit 2 or uncertain adapter selection; do not wake bots, open missions, draft adapters or update Claude/Codex plugins.
Run `chef doctor --runtime grok` for global config, verify `<plugin-root>/grok/scripts/han_state.py`, then repeat:

```text
chef grok-state snapshot --project "<project>"
```

Quote the stderr error and identify the failing discovery step: nearest .grok/.claude/.codex orchestrator adapter; HAN_ADAPTERS_DIR/projects.json and matching roots; HAN_REPO/adapters; or direct checkout adapters/. [Grok discovery](../../../skills/mission/references/adapter-schema.md) does not read Claude plugin settings or Codex config.toml. Check hook/package paths separately. Execution handoff belongs to `chef-mission-brief` after diagnosis.
