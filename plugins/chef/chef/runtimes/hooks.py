import json
import os
import sys
import time

from chef.guards.contracts import (
    ALIASES, CORRUPT_ACTIVE, GUARDED_TOOLS, HEARTBEAT_SECONDS, MISSION_ID, NO_ACTIVE, Active, Outcome,
)
from chef.infrastructure.paths import canonical_path


def runtime_of(payload, runtime=""):
    if runtime:
        return runtime
    if payload.get("han_runtime") in ("claude", "codex", "grok", "hermes"):
        return payload["han_runtime"]
    if os.environ.get("GROK_HOOK_EVENT") or os.environ.get("GROK_SESSION_ID"):
        return "grok"
    if "hookEventName" in payload or "subagentType" in payload:
        return "grok"
    return "claude"


def normalize_payload(payload, runtime=""):
    result = dict(payload)
    runtime = runtime_of(payload, runtime)
    result["han_runtime"] = runtime
    if runtime == "grok":
        renames = (
            ("sessionId", "session_id"), ("transcriptPath", "transcript_path"), ("toolName", "tool_name"),
            ("toolInput", "tool_input"), ("stopHookActive", "stop_hook_active"),
            ("lastAssistantMessage", "last_assistant_message"),
        )
        for source, target in renames:
            if target not in result and source in result:
                result[target] = result[source]
        if "hook_event_name" not in result:
            result["hook_event_name"] = "".join(part.title() for part in str(result.get("hookEventName", "")).split("_"))
        if not result.get("cwd"):
            result["cwd"] = result.get("workspaceRoot") or os.environ.get("GROK_WORKSPACE_ROOT", "")
        if not result.get("session_id"):
            result["session_id"] = os.environ.get("GROK_SESSION_ID", "")
    original_input = result.get("tool_input")
    tool_input = dict(original_input if isinstance(original_input, dict) else {})
    tool = ALIASES.get(result.get("tool_name"), result.get("tool_name")) if runtime == "grok" else result.get("tool_name")
    if runtime == "grok":
        if "file_path" not in tool_input and (tool_input.get("path") or tool_input.get("target_notebook")):
            tool_input["file_path"] = tool_input.get("path") or tool_input.get("target_notebook")
        if "content" not in tool_input and "contents" in tool_input:
            tool_input["content"] = tool_input["contents"]
    if runtime in ("codex", "grok", "hermes") and tool == "Bash":
        shell = str(tool_input.get("shell") or (os.environ.get("GROK_SHELL", "") if runtime == "grok" else ""))
        if "powershell" in shell.lower() or "pwsh" in shell.lower() or (os.name == "nt" and not shell):
            tool = "PowerShell"
    result["tool_name"] = tool
    result["tool_input"] = original_input if isinstance(original_input, str) else tool_input
    if runtime in ("claude", "codex") and os.environ.get("CHEF_HERMES_WORKER"):
        from chef.runtimes.hermes.workers import normalize_worker_payload, worker_record
        if worker_record().get("backend", "codex") != runtime:
            raise ValueError("Hermes worker hook runtime does not match its assigned backend")
        result = normalize_worker_payload(result)
        if runtime == "claude":
            from chef.runtimes.hermes.claude import validate_payload
            result = validate_payload(result)
    if os.environ.get("CHEF_WORKER_CONTEXT"):
        from chef.workers.context import normalize
        result = normalize(result, runtime)
    return result


class SharedAllowOnceError(ValueError):
    """Callers deny the invocation when an approval cannot safely be shared."""

def input_mapping(payload):
    value = payload.get("tool_input")
    return value if isinstance(value, dict) else {}


def resolved_payload(payload):
    if payload.get("han_runtime") == "grok":
        return payload
    tool_input = input_mapping(payload)
    tool_cwd = tool_input.get("cwd")
    if not isinstance(tool_cwd, str) or not tool_cwd:
        return payload
    base = payload.get("cwd") or os.getcwd()
    return {
        **payload, "han_origin_cwd": payload.get("cwd") or os.getcwd(),
        "cwd": os.path.abspath(os.path.join(base, tool_cwd)),
        "tool_input": {key: value for key, value in tool_input.items() if key != "cwd"},
    }


def normalize_shared_payload(payload):
    payload = dict(payload)
    if payload.get("tool_name") in ("exec_command", "functions.exec_command", "functions.exec", "exec"):
        payload["tool_name"] = "Bash"
    original_input = payload.get("tool_input")
    if not isinstance(original_input, dict):
        return normalize_payload(payload)
    tool_input = dict(original_input)
    if "command" in tool_input and "cmd" in tool_input and tool_input["command"] != tool_input["cmd"]:
        raise SharedAllowOnceError("shared allow-once has conflicting command aliases")
    if "command" not in tool_input and "cmd" in tool_input:
        tool_input["command"] = tool_input["cmd"]
    payload["tool_input"] = tool_input
    payload = normalize_payload(payload)
    cwd = tool_input.get("workdir") or tool_input.get("cwd")
    if payload.get("tool_name") not in ("Bash", "PowerShell") or not cwd:
        return payload
    if not isinstance(cwd, str):
        raise SharedAllowOnceError("shared allow-once has an invalid effective working directory")
    if not os.path.isabs(cwd):
        base = payload.get("cwd")
        if not isinstance(base, str) or not os.path.isabs(base):
            raise SharedAllowOnceError("shared allow-once has no absolute working-directory base")
        cwd = os.path.join(base, cwd)
    payload.setdefault("han_origin_cwd", payload.get("cwd") or os.getcwd())
    payload["cwd"] = canonical_path(cwd)
    tool_input = dict(payload["tool_input"])
    tool_input.pop("cwd", None)
    tool_input["workdir"] = payload["cwd"]
    payload["tool_input"] = tool_input
    return payload


def is_grok_subagent(payload):
    return payload.get("han_runtime") == "grok" and bool(payload.get("subagentType"))


_CONTROL_HINTS = ("chef_cli.py", "mission_control.py", "mission_state.py", "worker.py", "han-mission", "chef-mission")
_AMBIENT_TOOLS = (*GUARDED_TOOLS, "exec_command", "functions.exec_command", "functions.exec", "exec")

class HookContinue:
    __slots__ = ("hook_module", "payload", "runtime")
    def __init__(self, hook_module, payload, runtime):
        self.hook_module, self.payload, self.runtime = hook_module, payload, runtime

def active_path_of(state_dir):
    return os.path.join(state_dir, "ACTIVE")

def read_active(state_dir):
    try:
        with open(active_path_of(state_dir), encoding="utf-8-sig", errors="replace") as handle:
            text = handle.read()
    except FileNotFoundError:
        return NO_ACTIVE
    except OSError:
        return CORRUPT_ACTIVE
    if not text.lstrip().startswith("{"):
        return Active(text.splitlines()[0].strip() if text.strip() else "-", "", "")
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return CORRUPT_ACTIVE
    return Active(str(data.get("id") or "-"), str(data.get("session") or ""), str(data.get("openedAt") or ""), runtime=str(data.get("runtime") or ""))

def heartbeat(state_dir, payload, now=None):
    # mtime only, so a close that already removed ACTIVE is not undone
    session_id = str(payload.get("session_id") or "")
    active = read_active(state_dir) if session_id else NO_ACTIVE
    if not session_id or not active.id or active.corrupt or active.session != session_id:
        return
    now = time.time() if now is None else now
    try:
        if now - os.path.getmtime(active_path_of(state_dir)) >= HEARTBEAT_SECONDS:
            os.utime(active_path_of(state_dir), (now, now))
    except OSError:
        pass

def runs_in_other_session(active, payload):
    session_id = payload.get("session_id")
    if is_grok_subagent(payload) or not active.session or not session_id:
        return False
    return active.session != session_id

def participates_in_mission(active, payload):
    session, mission_id = payload.get("session_id"), active.id
    identified = not active.corrupt and bool(MISSION_ID.fullmatch(mission_id)) and ".." not in mission_id
    return identified and bool(active.session) and isinstance(session, str) and bool(session) and not runs_in_other_session(active, payload)

def _ambient_shell(payload):
    return (
        payload.get("han_runtime") != "hermes" and not payload.get("han_hermes_worker")
        and payload.get("tool_name") in _AMBIENT_TOOLS
    )

def classify(payload):
    worker = payload.get("han_worker") or payload.get("han_hermes_worker")
    if worker or os.environ.get("CHEF_WORKER_CONTEXT") or os.environ.get("CHEF_HERMES_WORKER") or not _ambient_shell(payload):
        return None
    try:
        normalized = resolved_payload(normalize_shared_payload(payload))
    except SharedAllowOnceError:
        return payload, False
    command = input_mapping(normalized).get("command")
    hinted = isinstance(command, str) and any(name in command.casefold() for name in _CONTROL_HINTS)
    blocked = normalized.get("han_worker") or normalized.get("han_hermes_worker") or normalized.get("han_origin_cwd")
    if blocked or normalized.get("tool_name") not in GUARDED_TOOLS or hinted:
        return None
    return normalized, isinstance(command, str)

def render_output(outcome):
    output, specific = {}, {}
    if outcome.messages:
        text = " / ".join(outcome.messages)
        output["systemMessage"] = text
        specific["additionalContext"] = f"미션 가드: {text}"
    if outcome.deny:
        specific["permissionDecision"], specific["permissionDecisionReason"] = "deny", outcome.deny
    if specific:
        output["hookSpecificOutput"] = {"hookEventName": "PreToolUse", **specific}
    return output

def emit_guard_failure(error, *, internal=False):
    if os.environ.get("CHEF_HERMES_WORKER") or os.environ.get("CHEF_WORKER_CONTEXT"):
        outcome = Outcome(deny=f"Chef 워커 가드 확인 실패: {error}")
    else:
        detail = f"내부 오류 ({error})" if internal else error
        outcome = Outcome(messages=[f"미션 가드 꺼짐: {detail}"])
    output = render_output(outcome)
    if output:
        sys.stdout.write(json.dumps(output, ensure_ascii=True))
        sys.stdout.flush()
