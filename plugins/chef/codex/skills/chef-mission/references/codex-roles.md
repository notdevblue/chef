# Codex role dispatch

The plugin ships six TOMLs in `codex/agents/`. Register missing files with `config register-native --runtime codex`. Existing files are left as they are. Restart and verify the registered name. If `agent_type` is unavailable or a role is missing, report that.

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

See [worker settings](../../../../../../docs/cross-runtime-workers.md). `config show --runtime codex` prints the effective model and effort. Use the host role when both match this session; otherwise dispatch that same role.
