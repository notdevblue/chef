# Grok roles

`grok inspect --json` shows the six roles under `grok/agents/`: `chef:researcher`, `chef:dev-small`, `chef:dev-medium`, `chef:verifier`, `chef:code-reviewer`, and `chef:reviewer-small`. Audit defaults to review. A missing explicit role is reported, not replaced.

`spawn_subagent` when the role is enabled and its model and effort match this session. Otherwise `chef dispatch` that same role (`--model`, `--reasoning-effort`). The root spawns. A child returns a split instead of spawning again.

Pass `subagent_type`, `description`, the whole `prompt`, and `cwd`. Wait with the host's wait tool. Stop a child for a real cancellation, not an early poll. Use the host's own file and shell tools.

Deep review is a fresh `chef:code-reviewer`. A narrow follow-up is `chef:reviewer-small`. See [verification](../../../../skills/mission/references/verification-workflow.md). Confirm `current_model_id` and `reasoning_effort` in the child `summary.json`.
