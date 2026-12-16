---
name: chef-mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use it whenever the user asks for a mission or for chef, at any size; the adapter, not this description, decides what may skip a mission. Triggers: 미션으로 진행, 미션 열어, 미션 이어서, chef로 해줘. Without an explicit mission, S runs through chef-run; M/L coordinate."
---

# Grok mission

Read the [shared procedure](../../../shared/skills/mission.md). This file is only the Grok difference.

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. Run `chef` as `python "<plugin-root>/chef_cli.py"`. Pass `--runtime grok` except for `unit` and `decision`. Dispatch: [one blocking command](../../../skills/mission/references/cross-runtime-workers.md).

[Grok roles](references/grok-roles.md) cover native tools. `spawn_subagent` keeps this session's model and effort, so a different config value uses dispatch. S uses chef-run. M and L, or an explicit mission, use this skill. Confirm the session id and that ACTIVE is this Grok session.

`<p4-wrapper>` is `<plugin-root>/grok/skills/chef-mission/scripts/p4c.py`. Distill, slots, and adapter-init are the sibling skills. Shared references live under `<plugin-root>/skills/mission/`.

## Always

- Open or resume with `mission enter` before any project write. When the user asks for a mission, enter it whatever the size; S opens with `--force-tier`.
- The coordinator writes records, dispatches, and reports. It does not edit project files. Design (A) and plan (B) content comes from an author role; the coordinator publishes it.
- An author does not judge its own work. A revision that applies user answers or changes a contract returns to the author and gets a deep review before it is published.
- A, B, and C are the user's approvals. Do not skip, infer, or self-approve them. Only the user waives a gate, for one mission, recorded with `decision add`.
- Record questions, answers, and approvals with the question CLI. A chat-only question or approval is not a record.
- Three review rounds or a passed timebox means stop, diagnose, and ask. It never permits publishing without review.
- After compaction or resume, run `mission context` and re-read the shared procedure before the next action.
