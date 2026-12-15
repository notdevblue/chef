# Slots

A slot is another workspace on the same stream. One session owns one mission. Configuration is in [adapter-schema.md](../../skills/mission/references/adapter-schema.md). Commands:

```text
chef slots --runtime <runtime> status [names...]
chef slots --runtime <runtime> create [names...] [--dry-run]
chef slots --runtime <runtime> refresh <names...> (--keep-local | --discard-local) [--dry-run]
chef slots --runtime <runtime> run <name> "<task>" [--refresh] [--editor]
chef slots --runtime <runtime> run <name> --resume
chef slots --runtime <runtime> remove <names...> --yes
chef dashboard --runtime <runtime> [--port 8765] [--open]
```

Other flags are in `chef slots --help` and `chef dashboard --help`.

Create, refresh, remove, and run need no open mission in this session. `status` is always allowed. Names come from `slots.names`. The scripts write `slots.tsv`; do not edit it. On failure, report the log under `<stateDir>/slots/` and stop.

`remove --yes` is irreversible and needs the user's confirmation. It refuses ACTIVE, open files, shelves, and pending changelists. `--discard-local` needs approval to throw away unrecorded edits. `--dry-run` only prints the plan.

`run` launches the runtime in the slot. `run --resume` continues the existing ACTIVE session. Hand-built terminal commands can drop the transcript. Avoid only Perforce `+l` files; other open files still proceed on this changelist, with sync and resolve before submit.

The dashboard is a local read-only server on `127.0.0.1`. Answers and approvals stay in the mission chat. Hermes uses native `chef_slot`; the same preparation rules apply.
