---
name: chef-slots
description: "Manage concurrent mission workspaces and sessions: inspect, create, refresh, resume and remove. Requires slots configuration; the dashboard works without slots."
---

# Codex slots

Read the entire [shared procedure](../../../shared/skills/slots.md) first; it owns common workflow, approvals and evidence. This file defines Codex differences.

`<plugin-root>` is three directories above this skill directory; resolve its absolute path.

Use [Codex adapter discovery](../chef-mission/references/adapter-schema.md); slots, locks and ACTIVE are shared with Claude. Launch `codex '$chef:chef-mission <goal>'`; resume with `codex '$chef:chef-mission resume mission'` via slots.terminal. `run <name> --resume --new-session` starts a fresh Codex conversation after an explicit handoff request when the original runtime/transcript is unavailable; the new session checks live ownership.
Windows background servers use Start-Process -WindowStyle Hidden. If host permissions block destructive options, ask the user to execute them. On POSIX explicitly start a configured service or `nohup <python> "<plugin-root>/chef_cli.py" dashboard ... > <private-log> 2>&1 &`; record PID/command and verify HTTP before reporting health.
Use runtimes.codex.slots.prepare for slot preparation; do not create Claude settings/memory links. Sync project AGENTS.md through VCS and verify Codex Unity MCP targets the slot projectPath. Declare private AGENTS.md/.codex/config.toml preparation explicitly. Users approve folder/hook trust; do not alter global Codex config.
Put per-launch instructions in runtimes.codex.slots.beforeRun. Quote values to preserve an empty session UUID; `{launchMode}` is new/resume/prepare, `{sessionId}` is the verified UUID (empty during create/refresh preparation). Positive slots.codexProjectDocMaxBytes sets instruction limits for new/resumed sessions. slots.codexAgentConfigs maps aliases to {configFile, description}; expanded paths must be absolute and exist after beforeRun. Dry-run shows explicit registration even before files exist. Omitted options preserve existing CLI behavior.
