---
name: mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use it whenever the user asks for a mission or for chef, at any size; the adapter, not this description, decides what may skip a mission. Triggers: 미션으로 진행, 미션 열어, 미션 이어서, chef로 해줘."
---

# Hermes mission

Read the [shared procedure](../../../shared/skills/mission.md). Resolve `<plugin-root>` three directories above this skill. Run `"<Chef CLI Python executable>" "<plugin-root>/chef_cli.py" … --runtime hermes` using the native context's absolute interpreter.
Stay in the current Hermes session. Select a prepared chef_slot and inspect chef_worker_status before opening; report unsupported required roles. Apply the selected slot to all work. Use chef_mission(action="open|resume|close", mission="<id>") and action="status", never terminal markers. External slots require configured entry checks and open's reservation before initialization/workspace commands.
Delegate through chef_delegate and the adapter backend: default hermes uses the current profile/auth and six Chef roles; codex, claude or a configured JSONL bridge are explicit alternatives. Receive answers/approvals through the existing channel.

## Always

- Open or resume with `mission enter` before any project write. When the user asks for a mission, enter it whatever the size; S opens with `--force-tier`.
- The coordinator writes records, dispatches, and reports. It does not edit project files. Design (A) and plan (B) content comes from an author role; the coordinator publishes it.
- An author does not judge its own work. A revision that applies user answers or changes a contract returns to the author and gets a deep review before it is published.
- A, B, and C are the user's approvals. Do not skip, infer, or self-approve them. Only the user waives a gate, for one mission, recorded with `decision add`.
- Record questions, answers, and approvals with the question CLI. A chat-only question or approval is not a record.
- Three review rounds or a passed timebox means stop, diagnose, and ask. It never permits publishing without review.
- After compaction or resume, run `mission context` and re-read the shared procedure before the next action.
