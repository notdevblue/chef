---
name: chef-mission
description: "Coordinate phased missions with research, implementation, verification, independent review and confirmations A/B/C. Supports start, resume and stop; requires an adapter. Use it whenever the user asks for a mission or for chef, at any size; the adapter, not this description, decides what may skip a mission. Triggers: 미션으로 진행, 미션 열어, 미션 이어서, chef로 해줘."
---

# Codex mission

Read the [shared procedure](../../../shared/skills/mission.md). This file is only the Codex difference.

`<plugin-root>` is three directories above this skill. Run `chef` as `python "<plugin-root>/chef_cli.py"`. Pass `--runtime codex` except for `unit` and `decision`. Dispatch: [one blocking command](../../../skills/mission/references/cross-runtime-workers.md).

Read [Codex roles](references/codex-roles.md). `config show --runtime codex` prints model, effort, and sources. Report a missing role instead of pasting its prompt. `rolePolicy.noDelegation: true` tells dev-medium to return a split. Hooks stay enabled in `/hooks`. Write project files only after the transition succeeds and ACTIVE matches.

`<p4-wrapper>` is `<plugin-root>/codex/skills/chef-mission/scripts/p4c.py`. Slots and adapter-init are `$chef:chef-slots` and `$chef:chef-adapter-init`. Adapter merge order is in [adapter-schema.md](../../../skills/mission/references/adapter-schema.md#merge-order).
