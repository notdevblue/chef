# Dispatch

```text
python "<plugin-root>/chef_cli.py" dispatch U1 --role researcher
python "<plugin-root>/chef_cli.py" dispatch U1 --role researcher --wait
python "<plugin-root>/chef_cli.py" unit add M1 --goal "Check the count" --files fruit.txt --done "fruit.txt matches the brief" --verify "python -m pytest -q" --timebox 30 --forbid - --human - --after -
python "<plugin-root>/chef_cli.py" unit set M1 --status doing
python "<plugin-root>/chef_cli.py" decision add --what "Count source" --chosen "fruit.txt" --why "It is the approved input" --affects M1
```

The unit brief is the prompt. Config chooses the runtime. `unit` and `decision` use the single ACTIVE runtime. Read `resultFile`. If the host role tool is refused, use the two dispatch lines. Other flags are in `dispatch --help`. Routing and role models: [worker settings](../../../../../docs/cross-runtime-workers.md).
