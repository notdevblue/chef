# Codex role dispatch

The plugin ships six TOMLs in `codex/agents/`. Register them under `${CODEX_HOME:-~/.codex}/agents/` or through slot config; installation alone does not register them. Use `config register-native --runtime codex` to add missing roles without overwriting existing files. Restart and verify the actual registered name. If `agent_type` is unavailable or a required role is missing, report the gap rather than passing its prompt to a generic agent.

| Purpose | Native role |
| --- | --- |
| Research | `chef:researcher` |
| Narrow implementation | `chef:dev-small` |
| Implementation | `chef:dev-medium` |
| Verification | `chef:verifier` |
| Deep review and audit | `chef:code-reviewer` |
| Narrow review and equivalent small document edits | `chef:reviewer-small` |

Use the merged adapter's role names and actual definitions. Audit defaults to review. Legacy `chef_*` and `chef_developer_*` aliases resolve to the new names, but register only `chef:*`. Native permissions inherit from the host, not a role-level sandbox.

Use fresh context for review, not an implementation fork. Pass the same pinned references and current diff/evidence. Follow [review policy](usage-policy.md). `rolePolicy.noDelegation: true` tells medium developers to return a proposed split instead of spawning. It does not remove tools. `runtimes.codex.rolePolicy` overrides base policy only for mission dispatch.

See [model authority](../../../../skills/mission/references/cross-runtime-workers.md#role-models). Use `config show --runtime codex` to check effective settings. Use managed dispatch if native model/effort cannot be confirmed. `config sync-native --runtime codex` updates existing bundled headers, not unrelated registrations, and needs a restart.
