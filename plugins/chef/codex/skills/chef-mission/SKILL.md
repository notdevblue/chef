---
name: chef-mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use it whenever the user asks for a mission or for chef, at any size; the adapter, not this description, decides what may skip a mission. Triggers: 미션으로 진행, 미션 열어, 미션 이어서, chef로 해줘."
---

# Codex mission

Read the [shared procedure](../../../shared/skills/mission.md). This file is only the Codex difference.

`<plugin-root>` is three directories above this skill. Run `chef` as `python "<plugin-root>/chef_cli.py"`. Pass `--runtime codex` except for `unit` and `decision`. Dispatch: [one blocking command](../../../skills/mission/references/cross-runtime-workers.md).

Read [Codex roles](references/codex-roles.md). `config show --runtime codex` prints model, effort, and sources. Report a missing role instead of pasting its prompt. `rolePolicy.noDelegation: true` tells dev-medium to return a split. Hooks stay enabled in `/hooks`. Write project files only after the transition succeeds and ACTIVE matches.

`<p4-wrapper>` is `<plugin-root>/codex/skills/chef-mission/scripts/p4c.py`. Slots and adapter-init are `$chef:chef-slots` and `$chef:chef-adapter-init`. Adapter merge order is in [adapter-schema.md](../../../skills/mission/references/adapter-schema.md#merge-order).

## Always

- Open or resume with `mission enter` before any project write. When the user asks for a mission, enter it whatever the size; S opens with `--force-tier`.
- The coordinator writes records, dispatches, and reports. It does not edit project files. Design (A) and plan (B) content comes from an author role; the coordinator publishes it.
- An author does not judge its own work. A revision that applies user answers or changes a contract returns to the author and gets a deep review before it is published.
- A, B, and C are the user's approvals. Do not skip, infer, or self-approve them. Only the user waives a gate, for one mission, recorded with `decision add`.
- Record questions, answers, and approvals with the question CLI. A chat-only question or approval is not a record.
- Three review rounds or a passed timebox means stop, diagnose, and ask. It never permits publishing without review.
- After compaction or resume, run `mission context` and re-read the shared procedure before the next action.
