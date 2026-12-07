# Run metrics, task queue, and model recommendations

These optional tools do not replace mission approval, verification, or independent review. Run them from `plugins/chef/skills/mission/scripts/` or use their absolute paths. The legacy aliases `observatory.py`, `supervisor.py`, and `routing.py` remain available. The archived Lab workflow is out of scope for new experiments.

## Run metrics

```sh
python run_metrics.py --source codex=<rollout.jsonl> --output <report.json>
python run_metrics.py --source manual=<metadata.jsonl> --output <report.csv> --format csv
```

Pass explicit files and optional `--activity-map`, `--project name=<path>`, `--mission-root name=<path>`, `--start`, and `--end`. There is no home scan or upload. Exported records omit source paths and raw messages. Keep the reports private.

Claude and Codex contribute documented observed token metadata. Grok native ACP contributes activity, not verified token totals. Missing values are JSON `null`, not zero, and tokens do not establish billing or successful execution. Explicit manual records use schema 1 and `kind: runtime_metadata`. Schema 2 reports recompute summaries on import. Legacy schema 1 report aggregates migrate in memory with unknown coverage. Unknown newer schemas fail closed.

Pass `--run-metrics-report <file>` to the dashboard for read-only HTML, JSON, and CSV at `/run-metrics`. Remove the flag to disable it. Legacy paths and flags still work.

## Task queue and dispatch

Use one authority home (`CHEF_SUPERVISOR_HOME`, default `~/.chef/supervisor`) and only its `queue.json` across supervising hosts. Schema 1 config maps project names to absolute `path`, registered `slots`, `runtimes`, and shared `resources`. Set positive `budgets.maxRuns`, `maxConcurrent`, `maxSeconds`, and `launchTimeoutSeconds`.

```sh
python task_queue.py --config <config.json> --state <home>/queue.json enqueue task-a --project sample --goal "Run approved checks" --priority 10
python task_queue.py --config <config.json> --state <home>/queue.json plan
python task_queue.py --config <config.json> --state <home>/queue.json dispatch --execute
python task_queue.py --config <config.json> --state <home>/queue.json reconcile
```

Use `--after <task>` for dependencies. Dispatch proposes unless `--execute` is present. Only the normal slot launcher runs. Unattended POSIX use requires a configured GUI terminal or tmux. No foreground or new Hermes sessions. Reconcile observes ACTIVE and validated completion, including C approval, receipts, and independent review, before releasing resources. Ambiguity or missing observations require an operator and retain reservations. Time budgets stop new dispatches, not existing children. Back up state before operator recovery and never reset a live queue or remove ACTIVE to disable it.

## Model recommendations

```sh
python model_recommendations.py --run-metrics-report <comparison.json> --baseline <name> --output <recommendations.json>
```

Only records matched by condition and strategy with observed boolean success are comparable. The report separates runtime, model, effort, role, and strategy, preserves unknown usage, and reports sample counts and Wilson intervals. Fewer than five independent outcomes per candidate and condition are insufficient by default. Fixtures and unmatched records cannot show a quality gain. No configuration is written. To disable the tools, stop calling them and preserve live queue state.
