---
name: distill
description: "Extract recorded user feedback from a session or mission, propose guidance/memory/plugin updates, and apply only selected candidates; also used before confirmation C."
---

# Claude distill

Read the entire [shared procedure](../../shared/skills/distill.md) first; it owns common workflow, approvals and evidence. This file defines Claude differences.

`<plugin-root>` is two directories above this skill directory; resolve its absolute path.

Use Bash: hook environment from `CLAUDE_ENV_FILE` is unavailable in PowerShell. For normal sessions omit `--transcript`; SessionStart exports current `HAN_TRANSCRIPT`. If absent, ask for the path; never select the newest file. For missions pass `--transcript` for every `mission_state.py transcripts` path.
Log: `HAN_DISTILL_LOG`, default ~/.claude/han/distill/log.tsv. Update existing memory, indexing new files in MEMORY.md unless the environment defines a more specific storage rule.
