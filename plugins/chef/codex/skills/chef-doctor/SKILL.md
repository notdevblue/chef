---
name: chef-doctor
description: "Diagnose installation, adapters, guards, ownership and versions. Only initialize or fill missing global config; leave other repairs and mission closure for approval."
---

# Codex doctor

Read the entire [shared procedure](../../../shared/skills/doctor.md) first; it owns common workflow, approvals and evidence. This file defines Codex differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path.

Use the current shell and [Codex discovery](../chef-mission/references/adapter-schema.md). After user approval, handle missions with `$chef:chef-mission`.
