# Dispatch inputs

`reference snapshot` and `brief --references` pin shared sources. `--freeze` stores copies. Use the same bundle for implement, fix, and review.

The implementer checks the whole change on the first pass and the cited lines on a fix. A self-check is not review. Reviewers start from a fresh context.

`ledger record` stores file evidence. `handoff` links a result without changing state. `unit add --input - --dry-run` checks a batch. Reuse a result that is still valid. Cancellation is not a clean review.

Claude JSONL totals are in [claude-usage.md](claude-usage.md). They are not billing. Cross-runtime metrics are in [autonomous-lab.md](autonomous-lab.md).
