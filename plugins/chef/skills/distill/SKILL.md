---
name: distill
description: "Extract recorded user feedback from a session or mission, propose guidance/memory/plugin updates, and apply only selected candidates; also used before confirmation C."
---

# Claude distill

Read the [shared procedure](../../shared/skills/distill.md). This file is the Claude difference.

`<plugin-root>` is two directories above this skill. SessionStart exports `HAN_TRANSCRIPT`. If it is missing, ask for the path. For a mission, pass every transcript path. The log defaults to `~/.claude/han/distill/log.tsv`.
