# Claude usage

```sh
chef usage --project example=<project> --start 2026-10-23T00:00:00Z --end 2026-10-24T00:00:00Z --output usage.json
```

Read local JSONL without model calls or state changes. Use timezone-bearing start (inclusive) and end (exclusive). `--claude-home` overrides `CLAUDE_CONFIG_DIR` or `~/.claude`. Repeat `--mission-root name=<path>` to override project state discovery. Reports omit prompt, response, and Advisor body text. Counters are observed maxima per request/message; Advisor is separate. Missing usage stays unknown. These totals are not billing or quota, and active logs may gain counters later.

Optional `--activity-map <file>` uses `schema: 1` and `activities` with actual `sessionId`, optional `agentId`, `taskKind`, and optional mission/unit/phase/attempt/start/end metadata. Use timezone-bearing `startedAt`/`endedAt`. Kinds are implementation, document, review, verification, coordination, and research. Never classify from prompt text. Report assigned, unknown, ambiguous and conflicting coverage.

Review metrics count explicit `--findings-count`, `--fixed-count`, and ledger retries. They are not unique bugs or total rework. Compare equivalent time/task scopes and disclose gaps. Use the host's account usage view for account limits.
