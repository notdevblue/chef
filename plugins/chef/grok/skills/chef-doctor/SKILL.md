---
name: chef-doctor
description: "Diagnose installation, adapters, guards, ownership and versions. Only initialize or fill missing global config; leave other repairs and mission closure for approval."
---

# Grok doctor

Read the [shared procedure](../../../shared/skills/doctor.md). This file is the Grok difference.

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. Run `chef doctor --runtime grok`, then `grok-state snapshot --project "<project>"`. Quote the error and name the discovery step that failed. Discovery does not read Claude plugin settings or Codex config. Hand off execution with chef-mission-brief.
