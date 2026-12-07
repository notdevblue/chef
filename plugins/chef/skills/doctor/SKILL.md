---
name: doctor
description: "Diagnose installation, adapters, guards, ownership and versions. Only initialize or fill missing global config; leave other repairs and mission closure for approval."
---

# Claude doctor

Read the entire [shared procedure](../../shared/skills/doctor.md) first; it owns common workflow, approvals and evidence. This file defines Claude differences.

`<plugin-root>` is two directories above this skill directory; resolve its absolute path.

Use Claude Bash. After user approval, handle missions with `/chef:mission`.
