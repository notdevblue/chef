# Grok roles

`grok inspect --json` shows the six roles under `grok/agents/`: `chef:researcher`, `chef:dev-small`, `chef:dev-medium`, `chef:verifier`, `chef:code-reviewer`, and `chef:reviewer-small`. Audit defaults to review. A missing explicit role is reported, not replaced.

Dispatch the named role. A child returns a split instead of spawning again.

Deep review is a fresh `code-reviewer`. A narrow follow-up is `reviewer-small`. See [verification](../../../../skills/mission/references/verification-workflow.md).
