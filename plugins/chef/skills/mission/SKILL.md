---
name: mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use it whenever the user asks for a mission or for chef, at any size; the adapter, not this description, decides what may skip a mission. Triggers: 미션으로 진행, 미션 열어, 미션 이어서, chef로 해줘."
---

# Claude mission

Read the [shared procedure](../../shared/skills/mission.md). This file is only the Claude difference.

`<plugin-root>` is two directories above this skill. Run `chef` as `python "<plugin-root>/chef_cli.py"`. Pass `--runtime claude` except for `unit` and `decision`, which use the ACTIVE runtime. Dispatch: [one blocking command](references/cross-runtime-workers.md).

`<p4-wrapper>` is `<plugin-root>/skills/mission/scripts/p4c.py`. Distill is `<plugin-root>/skills/distill/SKILL.md`. Slots and adapter-init are `/chef:slots` and `/chef:adapter-init`.

`config show --runtime claude` prints model, effort, and sources; pass `--stage followup` for a bound re-review. `rolePolicy.noDelegation: true` is a brief line. Code review uses `roles.review`; confirm and plan documents use `roles.reviewSmall`. For a job with 5–60 minute gaps, use the matching `*-long` profile (`experimental.cacheTtl: 1h`, Claude Code ≥2.1.248). Other flags are in `dispatch --help`.
