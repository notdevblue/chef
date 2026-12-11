# Develop and verify Chef

Read the [repository rules](../AGENTS.md). Keep behavior in `plugins/chef/chef/`, shared procedures in `plugins/chef/shared/skills/`, and only host-specific glue in runtime entrypoints. See [architecture](architecture.md).

## Tests

```sh
python -m pip install -r requirements-dev.txt
python tools/check_architecture.py
python tools/check_shared.py
python tools/generate_entrypoints.py
python tools/generate_role_tools.py
python tools/generate_role_defaults.py
python tools/generate_claude_profiles.py
python -m pytest -q -p no:cacheprovider
python tools/check_test_budget.py
```

- Integration tests cover runtime behavior, unit tests cover core implementation, and contract tests cover installed copies and compatibility entrypoints. Report what actually ran. CI covers Python 3.11 and 3.13 on Linux, macOS, and Windows, with a separate provider-free Hermes host check.
- Keep test/data files at 400 lines or fewer. The collection target is 300 and the hard ceiling is 999. Count drift and existing failures separately from regressions.
- `tools/check_architecture.py` also limits `plugins/chef/chef` source files to 400 lines. Files already over that limit are listed with their current count in `tools/source_line_ceilings.json`. A shorter file must lower that recorded count, and a file that is not listed cannot exceed 400.
- Update generated artifacts with the relevant tool's `--write`. Entry paths come from `tools/entrypoints.json`; shared Codex references are pointers. Role tool lines come from `chef.roles.tool_policy` through `tools/generate_role_tools.py`; then regenerate Claude long-cache profiles. A role-default change also requires regenerating native headers.
- For adapter policy changes, use `python plugins/chef/chef_cli.py guard-check --runtime <host> <adapter>`. Runtime mocks do not verify real logins, model dispatch, or gateway restart. Confirm those in the target host when affected.

## Legacy shared approval

Hermes and explicit guard integrations may share an exact one-line approval via `guard.allowOnceParticipants`; generic Claude, Codex, and Grok shell hooks do not consume it. Each trusted participant checks ownership, worker scope, protected inputs, and command shape first, then calls `consume_shared_allow_once` with `shared_once_context(adapter)`. Optional `allowOnceAuthorityFiles` binds up to eight unique absolute files by SHA-256. Optional trusted `allowOncePreflightCommand` runs before consumption.

A receipt is one use per participant and binds mission, ownership, runtime, tool-call ID, cwd, shell family, command, and config. Use the native `tool_use_id`, `tool_call_id`, or `call_id`; missing or conflicting IDs fail closed. Only POSIX and PowerShell families are supported. `False` means no match. On `SharedAllowOnceError` deny, and never restore a consumed approval after a receipt or command failure.

Follow the [release checklist](../AGENTS.md#release-checklist).
