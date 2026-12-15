# Adapter setup

`adapter.json` is machine policy and `adapter.md` is the project procedure. The field contract is [adapter-schema.md](../../skills/mission/references/adapter-schema.md). Personal paths go in ignored `local.json`. Check docs and `--help` against the code.

```text
chef_cli.py onboard --runtime <runtime>
chef guard-check --runtime <runtime> --doctor
chef guard-check --runtime <runtime> <adapter.json> <cases.json>
```

Confirm before writing: which services and role rows to save, where the adapter lives, and whether slots are wanted. Show model, effort, enabled, and priority for each role. Save `workers.mode`, `runtimes`, and `roleRouting` when agreed. Under `workers.roles`, save only `enabled` and `priority`.

Read-only research covers VCS and submit, verification commands, and slot preparation. Fill the keys you observed. Do not invent a stage, path, or command.

Guard deny covers submit, merge, push, history destruction, other units, and shared sync. Anchor the pattern on the executable or verb. Cases are private. Default cases live beside the adapter in `guard-cases.json`. Show the drafts and the check result, then save after approval.
