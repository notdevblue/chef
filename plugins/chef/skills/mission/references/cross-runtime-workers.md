# Dispatch

```text
python "<plugin-root>/chef_cli.py" dispatch U1 --role researcher
python "<plugin-root>/chef_cli.py" unit add M1 --goal "Check the count" --files fruit.txt --done "fruit.txt matches the brief" --verify "python -m pytest -q" --timebox 30 --forbid - --human - --after -
python "<plugin-root>/chef_cli.py" unit set M1 --status doing
python "<plugin-root>/chef_cli.py" decision add --what "Count source" --chosen "fruit.txt" --why "It is the approved input" --affects M1
```

The unit brief is the prompt. `dispatch` blocks until the worker exits; background it when the host can. Config chooses the worker runtime, model, and effort. `worker run --runtime` is the owning coordinator host; pin a worker with `--mode`. Omit `--mode` to keep auto priority. Use the host role when both match this session. A new host call for the same unit and role launches another job; repeating the same call collects it. Read-only jobs may run together. Overlapping writes fail closed. When several jobs exist, pass `--job`. `unit` and `decision` use the single ACTIVE runtime. Read `resultFile`. Other flags are in `dispatch --help`. Routing: [worker settings](../../../../../docs/cross-runtime-workers.md).
