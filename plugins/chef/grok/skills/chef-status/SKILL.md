---
name: chef-status
description: "Read mission and slot state from Grok CLI/Bot without writes. Execution is a separate chef-mission-brief handoff."
---

# chef-status

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. Read project files, adapters, mission records, and ACTIVE. Do not write mission state or change slots.

`chef grok-state snapshot` writes nothing; flags are in `--help`. Exit 0 is the snapshot. Exit 2 is an adapter failure; use chef-doctor. Report the current project, ACTIVE missions, and which slots are ready. Do not invent state.
