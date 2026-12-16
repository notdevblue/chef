---
name: mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use it whenever the user asks for a mission or for chef, at any size; the adapter, not this description, decides what may skip a mission. Triggers: 미션으로 진행, 미션 열어, 미션 이어서, chef로 해줘."
---

# Claude mission

Read the [shared procedure](../../shared/skills/mission.md). This file is only the Claude difference.

`<plugin-root>` is two directories above this skill. Run `chef` as `python "<plugin-root>/chef_cli.py"`. Pass `--runtime claude` except for `unit` and `decision`, which use the ACTIVE runtime. Dispatch: [one blocking command](references/cross-runtime-workers.md).

`<p4-wrapper>` is `<plugin-root>/skills/mission/scripts/p4c.py`. Distill is `<plugin-root>/skills/distill/SKILL.md`. Slots and adapter-init are `/chef:slots` and `/chef:adapter-init`.

`config show --runtime claude` prints model, effort, and sources. `rolePolicy.noDelegation: true` is a brief line. Deep review uses `roles.review`; a narrow follow-up uses `roles.reviewSmall`. For a job with 5–60 minute gaps, use the matching `*-long` profile (`experimental.cacheTtl: 1h`, Claude Code ≥2.1.248). Other flags are in `dispatch --help`.

## Always

- Open or resume with `mission enter` before any project write. When the user asks for a mission, enter it whatever the size; S opens with `--force-tier`.
- The coordinator writes records, dispatches, and reports. It does not edit project files. Design (A) and plan (B) content comes from an author role; the coordinator publishes it.
- An author does not judge its own work. A revision that applies user answers or changes a contract returns to the author and gets a deep review before it is published.
- A, B, and C are the user's approvals. Do not skip, infer, or self-approve them. Only the user waives a gate, for one mission, recorded with `decision add`.
- Record questions, answers, and approvals with the question CLI. A chat-only question or approval is not a record.
- Three review rounds or a passed timebox means stop, diagnose, and ask. It never permits publishing without review.
- After compaction or resume, run `mission context` and re-read the shared procedure before the next action.
- A native role spawn passes the configured model. When the host cannot set the configured values, dispatch the role.
