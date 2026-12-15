---
name: chef-distill
description: "Extract recorded user feedback from a session or mission, propose guidance/memory/plugin updates, and apply only selected candidates; also used before confirmation C."
---

# Grok distill

Read the [shared procedure](../../../shared/skills/distill.md). This file is the Grok difference.

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. Use the SessionStart transcript, including ACP `updates.jsonl`. Do not pick the newest file or `HAN_TRANSCRIPT`. For a mission, pass every path from `mission_state.py transcripts`. If extract finds nothing, record `--verdict 확인` for that `--until`. The log defaults to `$GROK_HOME/han/distill/log.tsv`.
