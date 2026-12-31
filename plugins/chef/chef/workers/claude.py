"""Claude Code worker command, settings sources, and result parsing."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from chef.infrastructure import configuration
from chef.infrastructure.errors import UsageError
from chef.infrastructure.paths import same_path
from chef.infrastructure.storage import atomic_write_text
from chef.locations import PLUGIN_ROOT
from chef.mission.spec import check_commands
from chef.roles import tool_policy


def selected_settings(cwd, env):
    """Known user/start/local-root sources; managed settings remain CLI-owned."""
    root = Path(cwd)
    profile = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    if not profile.is_absolute():
        profile = root / profile
    paths = [profile / "settings.json", root / ".claude/settings.json", root / ".claude/settings.local.json"]
    repository = next((candidate for candidate in (root, *root.parents)
                       if (candidate / ".git").exists()), None)
    if os.name != "nt" and repository is not None and not same_path(repository, Path.home()):
        owned = all(not path.exists() or path.stat().st_uid == os.getuid()
                    for path in (repository, repository / ".git", repository / ".claude"))
        if owned:
            git = shutil.which("git")
            if not git:
                raise ValueError("cannot determine Claude local settings source without Git")
            result = subprocess.run([git, "-C", str(repository), "worktree", "list", "--porcelain", "-z"],
                                    capture_output=True, text=True, encoding="utf-8", timeout=15, env=env, cwd=cwd)
            first = result.stdout.split("\x00", 1)[0]
            if result.returncode or not first.startswith("worktree "):
                raise ValueError("cannot determine Claude main-worktree local settings source")
            paths.append(Path(first[len("worktree "):]) / ".claude/settings.local.json")
    return list(dict.fromkeys(path.absolute() for path in paths))


def tools_for(role):
    return tool_policy.tools("claude", role)


def fixed_settings(tools):
    def hook(script):
        return {"type": "command", "command": sys.executable,
                "args": ["-P", str(PLUGIN_ROOT / "hooks" / script)], "timeout": 10,
                "onFailure": "block"}

    return {"disableAllHooks": False,
            "permissions": {"defaultMode": "dontAsk", "allow": list(tools), "deny": ["Agent", "Task"]},
            "hooks": {"SessionStart": [{"hooks": [hook("session_rules.py")]}],
                      "PreToolUse": [{"hooks": [hook("mission_guard.py")]}]}}


def command_for(path, role, config, *, settings_path, probe=False, tools=None):
    tools = ("Bash",) if probe else (tools_for(role) if tools is None else tools)
    command = [path, "-p", "--output-format", "stream-json", "--verbose",
            "--settings", str(settings_path), "--setting-sources", "",
            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--permission-mode", "dontAsk", "--permission-prompts", "none",
            "--tools", ",".join(tools), "--allowedTools", ",".join(tools),
            "--disallowedTools", "Agent,Task", "--no-session-persistence",
            "--append-system-prompt", config["instructions"]]
    if config["model"] not in ("", "inherit"):
        command.extend(("--model", config["model"]))
    if config["effort"] not in ("", "inherit"):
        command.extend(("--effort", config["effort"]))
    return command


def worker_settings(path, tools, cwd, settings, environment):
    """Retain native permission rules without importing a second hook set."""
    owned_tools = [tool for tool in tools if tool != "Bash"]
    effective = fixed_settings(owned_tools)
    effective["forceLoginMethod"] = "claudeai"
    permissions = effective["permissions"]
    native_env = environment("claude", cwd, settings)
    for source in selected_settings(cwd, native_env):
        if not source.exists():
            continue
        value = json.loads(source.read_text(encoding="utf-8-sig"))
        declared = value.get("permissions", {}) if isinstance(value, dict) else {}
        if not isinstance(declared, dict):
            continue
        # Let the host interpret these rules. In particular a Chef-owned
        # tool setting cannot override a real native deny or require a prompt.
        for key in ("allow", "ask", "deny", "additionalDirectories"):
            rules = declared.get(key)
            if isinstance(rules, list) and all(isinstance(rule, str) for rule in rules):
                permissions[key] = list(dict.fromkeys([*permissions.get(key, ()), *rules]))
    try:
        located = configuration.locate(cwd, "claude")
        adapter = configuration.read_adapter(located.adapter_path, "claude", project=located.project)
        checks = check_commands(adapter.get("verify") if isinstance(adapter.get("verify"), dict) else {})
    except (OSError, ValueError, RuntimeError, UsageError):
        checks = []
    shells = [tool for tool in tools if tool in ("Bash", "PowerShell")]
    permissions["allow"] = list(dict.fromkeys([
        *permissions.get("allow", ()),
        *(f"{tool}({command})" for command in checks for tool in shells)]))
    atomic_write_text(path, json.dumps(effective), creation_mode=0o600)
    return owned_tools


def parse_result(result, role):
    terminal = None
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            terminal = event
    ok = bool(result.returncode == 0 and terminal and terminal.get("subtype") == "success"
              and terminal.get("is_error") is not True)
    error = ""
    if not ok:
        error = "Claude worker did not return a successful terminal result"
        if terminal:
            error += ": " + str(terminal.get("errors") or terminal.get("result") or terminal.get("subtype"))[-1500:]
        elif result.stderr:
            error += ": " + result.stderr[-1500:]
    return {"ok": ok, "runtime": "claude", "role": "chef:" + role,
            "exit_code": result.returncode, "result": str((terminal or {}).get("result") or ""), "error": error}
