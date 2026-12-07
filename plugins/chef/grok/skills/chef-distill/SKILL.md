---
name: chef-distill
description: "Extract recorded user feedback from a session or mission, propose guidance/memory/plugin updates, and apply only selected candidates; also used before confirmation C."
---

# Grok distill

Read the entire [shared procedure](../../../shared/skills/distill.md) first; it owns common workflow, approvals and evidence. This file defines Grok differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path. Verify `.grok-plugin/plugin.json`; otherwise read the active chef path from `grok inspect --json`.

Use the explicit SessionStart (`new`/`load`) context or session transcript path, including supported ACP updates.jsonl. Never guess/select newest files or use Claude HAN_TRANSCRIPT. Pass every path returned by `mission_state.py transcripts` for missions, and no others.
Do not invent feedback absent from extract output. If none remains, say so and advance only the watermark with `record --verdict 확인` (required CLI enum). Use that session's extracted `--until`; `--all` restarts extraction. Log: HAN_DISTILL_LOG, default `$GROK_HOME/han/distill/log.tsv` (home defaults to ~/.grok). Follow current memory rules.
