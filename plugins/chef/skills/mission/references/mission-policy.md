# Mission transition policy

Optional `guard.missionPolicyCommand` is trusted literal argv for Claude, Codex, and Grok. API `chef.guards.policy.MISSION_POLICY_API` is 1. It receives normalized UTF-8 tool payload JSON on stdin and runs in the invocation cwd without a shell. It judges open/resume/close only; Chef owns state.

Exit zero with empty stdout or explicit `hookSpecificOutput.permissionDecision: "allow"` (without a top-level `decision`) permits. Other output, denial, invalid JSON/UTF-8, nonzero exit, launch failure, timeout (8 seconds), or more than 65,536 bytes in either output stream denies.

Run under the canonical ACTIVE lock after validating the adapter and registered entry. Never recurse into a mission transition or take the same lock. Other vetoes must be represented here if they must precede state mutation. This is not an OS sandbox.
