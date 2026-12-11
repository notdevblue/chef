# Grok role dispatch

Verify actual role names and source paths under `grok/agents/` in `grok inspect --json`: `chef:researcher`, `chef:dev-small`, `chef:dev-medium`, `chef:verifier`, `chef:code-reviewer`, and `chef:reviewer-small`. Use merged `roles` and `runtimes.grok.roles`. Audit defaults to review. Map known `chef_*`, `chef_developer_*`, `code-reviewer`, and `chef:reviewer` aliases to shipped names. Do not replace missing explicit roles with generic ones.

Call `spawn_subagent` when `workers.roles.<role>.grok.enabled` is not false and model/effort match the role file. `rolePolicy.noDelegation: true` adds a no-delegation brief and does not turn `spawn_subagent` off.

The root alone spawns. If a child needs to split work, it returns proposed ownership, contracts and verification to the root. No deeper dispatch even if a profile would allow it. Use the exposed tool schema:

- `spawn_subagent`: pass `subagent_type`, `description`, complete `prompt`, and actual `cwd`; background is optional. Do not invent a worktree.
- `get_command_or_subagent_output`: wait by `task_ids` and `timeout_ms`, or use the native wait tool. A pending response is not failure. Inspect valid returned evidence before retrying a cancellation.
- `kill_command_or_subagent`: stop for an actual cancellation or limit, not an early poll. Use `send_subagent_message` only if exposed. Do not use `resume_from` for independent reviews.
- Use actual host file, shell and MCP tool names. Do not call internal normalization names or substitute Claude/Codex tools.

## Review

Use the Chef [verification and findings workflow](../../../../skills/mission/references/verification-workflow.md), including review limits and conditions for closed-low. Default to a fresh `chef:code-reviewer` for deep review and fresh `chef:reviewer-small` for narrow review. Provide the same pinned source, scope, evidence and comparison to each role. Keep suggestions separate; do not run the generic implement skill's nit-fix loop.

See [global model settings](../../../../skills/mission/references/cross-runtime-workers.md#role-models). Shipped native roles inherit the Grok model. Confirm actual `current_model_id` and `reasoning_effort` in the child `summary.json`; report unsupported effort or missing evidence. If observed model or effort differs from the role file, use dispatch instead of another spawn. Read-only role prompts do not create a sandbox.
