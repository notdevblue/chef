---
name: chef-distill
description: "Extract recorded user feedback from a session or mission, propose guidance/memory/plugin updates, and apply only selected candidates; also used before confirmation C."
---

# Codex distill

Read the entire [shared procedure](../../../shared/skills/distill.md) first; it owns common workflow, approvals and evidence. This file defines Codex differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path.

Pass the SessionStart context's current transcript path via `--transcript`; Codex hooks do not alter parent environment or use CLAUDE_ENV_FILE. If absent, match CODEX_THREAD_ID or CODEX_SESSION_ID exactly to `<CODEX_HOME>/sessions/**/rollout-*-<id>.jsonl` and verify `session_meta.payload.id`. Default CODEX_HOME: ~/.codex. Ask if uncertain; never choose by newest file or cwd.
For missions pass every `mission_state.py transcripts` path, including other runtimes, and report missing transcripts. Read response_item conversation messages, excluding duplicate events, tool output, reasoning and injected instructions.
Log: HAN_DISTILL_LOG, default `<CODEX_HOME>/han/distill/log.tsv`. Follow current memory storage rules, including note-only requirements.
