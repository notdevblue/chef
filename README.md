# Chef

Chef coordinates development missions in Claude Code, Codex CLI, Grok CLI, and Hermes Agent. Delegate research, implementation, verification, and review, pause for decisions, and resume from saved state. Use slots to work on separate tasks in parallel.

## Install

Use Python 3.11+ and your runtime's CLI.

```sh
# Codex
codex plugin marketplace add https://github.com/notdevblue/chef.git
codex plugin add chef@chef-codex

# Claude Code
claude plugin marketplace add https://github.com/notdevblue/chef.git
claude plugin install chef@chef --scope user

# Grok
grok plugin marketplace add https://github.com/notdevblue/chef.git
grok plugin install chef@chef --trust
grok inspect
```

If Claude and Grok share a machine, check [Grok registration](docs/install.md#grok-registration). For Hermes on macOS or Linux, follow the [native plugin guide](plugins/chef/hermes/README.md).

## Quick start

[Prepare the host](docs/install.md#first-dispatch), then open your project and run the adapter and mission skills. An adapter describes your workspace and how to verify changes.

| Host | Create an adapter | Start work |
| --- | --- | --- |
| Claude | `/chef:adapter-init` | `/chef:mission <task>` |
| Codex | `$chef:chef-adapter-init` | `$chef:chef-mission <task>` |
| Grok | `chef-adapter-init` | `chef-run <task>` |
| Hermes | `skill_view(name="chef:adapter-init")` | Load `chef:mission` and describe the task |

First ask the researcher to read one file and verify its answer. For managed workers, use `python <plugin-root>/chef_cli.py dispatch <unit> --role <role>`. Repeat the same call to collect the existing result. Set `workers.mode` to `native` to stay on the current service. Set model and effort under `workers.roles.<role>.<runtime>` in `~/.chef/config.json`. See [worker settings](docs/cross-runtime-workers.md).

[Install and update](docs/install.md) · [Develop and test](docs/development.md) · [Architecture](docs/architecture.md) · [Metrics and queue](docs/autonomous-lab.md)
