# Grok roles

`grok inspect --json` shows the six roles under `grok/agents/`: `chef:researcher`, `chef:dev-small`, `chef:dev-medium`, `chef:verifier`, `chef:code-reviewer`, and `chef:reviewer-small`. Audit defaults to review. A missing explicit role is reported, not replaced.

Dispatch the named role. A child returns a split instead of spawning again.

Code review is a fresh `code-reviewer`. Confirm and plan documents use `reviewer-small`. A bound follow-up keeps that role; `config show --stage followup` prints model and effort. See [verification](../../../../skills/mission/references/verification-workflow.md).
