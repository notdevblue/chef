# Doctor

`chef doctor --runtime <runtime>` checks the install. It creates or fills `~/.chef/config.json` and leaves invalid JSON untouched. `chef health --runtime <runtime> --project <folder>` is read-only. `--repair` rewrites generated artifacts. Other flags are in `--help`.

FAIL exits 1. Summarize the cause and the next action.

- Discovery must match the plugin that is running. An invalid path fails.
- `active` shows a stale-close preview and does not close by itself.
- Worker and role checks do not prove a live login or a successful dispatch.
- Missing Codex role files: `config register-native --runtime codex`, then a new session. Existing files stay.
- Model and effort come from the global config. `rolePolicy.noDelegation` is a boolean brief line.
