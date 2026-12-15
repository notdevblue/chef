---
name: chef-distill
description: "Extract recorded user feedback from a session or mission, propose guidance/memory/plugin updates, and apply only selected candidates; also used before confirmation C."
---

# Codex distill

Read the [shared procedure](../../../shared/skills/distill.md). This file is the Codex difference.

`<plugin-root>` is three directories above this skill. Pass `--transcript`. Match `CODEX_THREAD_ID` or `CODEX_SESSION_ID` to `rollout-*-<id>.jsonl` and check `session_meta.payload.id`. Do not pick the newest file. For a mission, pass every transcript path. The log defaults to `<CODEX_HOME>/han/distill/log.tsv`.
