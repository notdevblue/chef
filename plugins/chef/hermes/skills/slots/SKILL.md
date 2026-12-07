---
name: slots
description: "Manage concurrent mission workspaces and sessions: inspect, create, refresh, resume and remove. Requires slots configuration; the dashboard works without slots."
---

# Hermes slots

Read the [shared procedure](../../../shared/skills/slots.md). Use the native context's absolute Chef CLI Python executable even before slot setup. Prepare via existing slots.py --runtime hermes; do not use run. Bind the current task without a terminal using chef_slot(project="/absolute/project", name="slot1"); same-session resume uses resume=true. dry_run skips binding/preparation.
