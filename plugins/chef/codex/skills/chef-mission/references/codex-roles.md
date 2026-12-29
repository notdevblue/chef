# Codex roles

Register missing files with `config register-native --runtime codex`. Existing files stay. Restart and check the registered name. Report a missing role or a missing `agent_type`.

| Purpose | Role |
| --- | --- |
| Research | `chef:researcher` |
| Narrow implementation | `chef:dev-small` |
| Implementation | `chef:dev-medium` |
| Verification | `chef:verifier` |
| Code review and audit | `chef:code-reviewer` |
| Document review | `chef:reviewer-small` |

Audit defaults to review. Register only `chef:*` names. Review uses a fresh context and the same pinned sources. A bound follow-up keeps the same review role. `rolePolicy.noDelegation: true` tells dev-medium to return a split. `config show --runtime codex` prints model and effort; pass `--stage followup` for a bound re-review. Dispatch the named role.
