---
name: mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use direct work for small one- or two-file changes."
---

# Claude mission

Read the [shared procedure](../../shared/skills/mission.md). This file is only the Claude difference.

`<plugin-root>` is two directories above this skill. Run `chef` as `python "<plugin-root>/chef_cli.py"`. Pass `--runtime claude` except for `unit` and `decision`, which use the ACTIVE runtime. Dispatch: [one blocking command](references/cross-runtime-workers.md).

`<p4-wrapper>` is `<plugin-root>/skills/mission/scripts/p4c.py`. Distill is `<plugin-root>/skills/distill/SKILL.md`. Slots and adapter-init are `/chef:slots` and `/chef:adapter-init`.

`config show --runtime claude` prints model, effort, and sources. `rolePolicy.noDelegation: true` is a brief line. Deep review uses `roles.review`; a narrow follow-up uses `roles.reviewSmall`. For a job with 5–60 minute gaps, use the matching `*-long` profile (`experimental.cacheTtl: 1h`, Claude Code ≥2.1.248). Other flags are in `dispatch --help`.
