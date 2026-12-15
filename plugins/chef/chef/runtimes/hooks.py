import os

from chef.guards.contracts import ALIASES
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
        for source, target in (
            ("sessionId", "session_id"),
            ("transcriptPath", "transcript_path"),
            ("toolName", "tool_name"),
            ("toolInput", "tool_input"),
            ("stopHookActive", "stop_hook_active"),
            ("lastAssistantMessage", "last_assistant_message"),
        ):
            if target not in result and source in result:
                result[target] = result[source]
        if "hook_event_name" not in result:
            result["hook_event_name"] = "".join(
                part.title() for part in str(result.get("hookEventName", "")).split("_")
            )
        if not result.get("cwd"):
            result["cwd"] = result.get("workspaceRoot") or os.environ.get("GROK_WORKSPACE_ROOT", "")
        if not result.get("session_id"):
            result["session_id"] = os.environ.get("GROK_SESSION_ID", "")
    original_input = result.get("tool_input")
    tool_input = original_input
    if not isinstance(tool_input, dict):
        tool_input = {}
    tool_input = dict(tool_input)
    tool = result.get("tool_name")
    if runtime == "grok":
        tool = ALIASES.get(tool, tool)
        if "file_path" not in tool_input:
            path = tool_input.get("path") or tool_input.get("target_notebook")
            if path:
                tool_input["file_path"] = path
        if "content" not in tool_input and "contents" in tool_input:
            tool_input["content"] = tool_input["contents"]
    if runtime in ("codex", "grok", "hermes") and tool == "Bash":
        shell = str(tool_input.get("shell") or "")
        if runtime == "grok" and not shell:
            shell = os.environ.get("GROK_SHELL", "")
        shell = shell.lower()
        if "powershell" in shell or "pwsh" in shell or (os.name == "nt" and not shell):
            tool = "PowerShell"
    result["tool_name"] = tool
    if isinstance(original_input, str):
        result["tool_input"] = original_input
    else:
        result["tool_input"] = tool_input
    if runtime in ("claude", "codex") and os.environ.get("CHEF_HERMES_WORKER"):
        from chef.runtimes.hermes.workers import normalize_worker_payload, worker_record

        record = worker_record()
        backend = record.get("backend", "codex")
        if backend != runtime:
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
    """An approval cannot safely be shared; callers must deny the invocation."""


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
        **payload,
        "han_origin_cwd": payload.get("cwd") or os.getcwd(),
        "cwd": os.path.abspath(os.path.join(base, tool_cwd)),
        "tool_input": {key: value for key, value in tool_input.items() if key != "cwd"},
    }


def normalize_shared_payload(payload):
    """Normalize native shell aliases and their effective invocation directory."""
    payload = dict(payload)
    tool = payload.get("tool_name")
    if tool in ("exec_command", "functions.exec_command", "functions.exec", "exec"):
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
    if payload.get("tool_name") in ("Bash", "PowerShell"):
        cwd = tool_input.get("workdir") or tool_input.get("cwd")
        if cwd:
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
