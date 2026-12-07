---
name: chef-status
description: "Read mission and slot state from Grok CLI/Bot without writes. Execution is a separate chef-mission-brief handoff."
---

# chef-status

Resolve `<plugin-root>` three directories above this skill and verify .grok-plugin/plugin.json, or inspect the active chef path with `grok inspect --json`. Bots without CLI access may use configured HAN_REPO/plugins/chef.

Read only: project code, adapters, local.json, mission.md, TSV and ACTIVE. Do not call mission-state writes or slots create/refresh/run/remove. SessionStart new/load context is not mission progress evidence.

```text
chef grok-state snapshot --project "<project>"
```

Without --project, discovery starts at cwd. Exit 0 succeeds; 2 means adapter/usage failure. Use output as evidence; invent no state. Discovery: nearest .grok/.claude/.codex orchestrator adapter, then HAN_ADAPTERS_DIR, HAN_REPO/adapters or direct-checkout adapters/. Use chef-doctor for failure and chef-mission-brief for handoff.
Report cwd/project, main ACTIVE and other ongoing missions, slot states/ACTIVE and empty ready slots. Warn against overlapping a new task on occupied main/slots.
