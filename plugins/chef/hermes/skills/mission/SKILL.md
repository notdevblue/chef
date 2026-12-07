---
name: mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use direct work for small one- or two-file changes."
---

# Hermes mission

Read the [shared procedure](../../../shared/skills/mission.md). Resolve `<plugin-root>` three directories above this skill. Run `"<Chef CLI Python executable>" "<plugin-root>/chef_cli.py" … --runtime hermes` using the native context's absolute interpreter.
Stay in the current Hermes session. Select a prepared chef_slot and inspect chef_worker_status before opening; report unsupported required roles. Apply the selected slot to all work. Use chef_mission(action="open|resume|close", mission="<id>") and action="status", never terminal markers. External slots require configured entry checks and open's reservation before initialization/workspace commands.
Delegate through chef_delegate and the adapter backend: default hermes uses the current profile/auth and six Chef roles; codex, claude or a configured JSONL bridge are explicit alternatives. Receive answers/approvals through the existing channel.
