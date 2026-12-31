---
name: chef-run
description: "Execute or resume Grok project work. Handle S directly; coordinate M/L through chef-mission. Use chef-status for read-only queries."
---

# chef-run

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. Read the project rules. Global rules live in `~/.grok/rules/`. Stay in the current root. Use chef-mission-brief to wake a bot in a different root.

1. Start or resume with the entry command in chef-mission.
2. Read `grok-state snapshot` and `mission active`. Do not invent an id.
3. An active mission, or M/L work, follows chef-mission. S without a mission is direct work. An explicit S mission opens with a warning.
4. New design or scope needs approval. Submit, push, and deploy need their own approval.
5. Write mission records through the mission and slot commands. Report the model and effort the child ran.
