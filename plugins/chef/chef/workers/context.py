"""Per-attempt hook context connecting an external CLI to its parent mission.

This is a cooperative tool policy. It does not sandbox arbitrary helper programs.
"""

import json
import os
import shutil
import tempfile
from pathlib import Path

from chef.infrastructure.fingerprints import execution_digest as implementation_digest
from chef.infrastructure.locking import process_alive
from chef.infrastructure.paths import inside_real_root, is_link, same_literal_path, same_path
from chef.infrastructure.storage import atomic_write_text
from chef.locations import PLUGIN_ROOT
from chef.mission.unit_scope import mission_control_file
from chef.roles import tool_policy

ENV = "CHEF_WORKER_CONTEXT"
SCRATCH_ENV = "CHEF_WORKER_SCRATCH"
EVIDENCE_ENV = "CHEF_WORKER_EVIDENCE"
SHELL_TOOLS = tool_policy.SHELL_NAMES
PROJECT_LIFECYCLE_TIMEOUT = 330
CONTROL_ENTRYPOINTS = tuple(PLUGIN_ROOT / name for name in (
    "chef_cli.py", "mission_control.py", "worker.py", "hooks/mission_entry.py",
    "skills/mission/scripts/mission_entry.py", "skills/mission/scripts/mission_state.py",
    "codex/skills/chef-mission/scripts/mission_entry.py",
    "codex/skills/chef-mission/scripts/mission_state.py", "grok/scripts/mission_entry.py"))


def read():
    path = os.environ.get(ENV)
    if not path:
        return None
    source = Path(path)
    if not source.is_absolute() or is_link(source):
        raise ValueError("worker context must be an absolute, non-link file")
    value = json.loads(source.read_text(encoding="utf-8"))
    registered = value.get("contextPath")
    if value.get("owner", {}).get("lease") and (
            not isinstance(registered, str) or not Path(registered).is_absolute()
            or os.path.normcase(os.path.abspath(source)) != os.path.normcase(os.path.abspath(registered))):
        raise ValueError("worker context was read from a different file than the live registration")
    if value.get("schema") != 1 or not process_alive(value["pid"]):
        raise ValueError("expired or incompatible Chef worker context")
    if value.get("digest") != implementation_digest():
        from chef.workers.releases import InstallMismatch, manifest_version, record_rejection

        try:
            record_rejection(source.parent, value)
        except OSError:
            pass
        owner = value.get("owner") if isinstance(value.get("owner"), dict) else {}
        writer = value.get("release")
        reader = value.get("backend")
        raise InstallMismatch(
            owner.get("runtime") if isinstance(owner.get("runtime"), str) and owner.get("runtime") else "coordinator",
            writer if isinstance(writer, str) and writer else "unknown",
            reader if isinstance(reader, str) and reader else "worker",
            manifest_version() or "unknown",
        )
    cancel_path = Path(value.get("cancelPath") or Path(path).parent / "cancel.json")
    if value.get("revoked") or cancel_path.exists():
        raise ValueError("Chef worker permission was revoked")
    owner = value["owner"]
    from chef.guards import mission

    active = mission.read_active(owner["state"])
    if (active.corrupt or active.id != owner["mission"] or active.session != owner["session"]
            or active.runtime not in ("", owner["runtime"])):
        raise ValueError("Chef worker parent ownership changed")
    return value


def unacknowledged(data, completed, result, error, *, runtime, role, supervised):
    """Prefer a recorded install mismatch over a missing SessionStart acknowledgement."""
    from chef.workers import backends, releases

    mismatch = releases.read_rejection(Path(data["contextPath"]).parent)
    if mismatch is not None:
        raise mismatch from error
    prework = (not supervised and not (data.get("guard") and role in ("dev-small", "dev-medium"))
               and not result.get("session_id") and result.get("errorCode") == "rate_limited"
               and all(event.get("type") in ("error", "turn.failed") for event in backends.events(completed.stdout)))
    if prework:
        raise backends.RateLimited(runtime, {**result, "runtime": runtime}) from error
    failure = backends.startup_failure(completed)
    if failure is not None:
        return {**failure, "runtime": runtime}
    message = "worker task hooks did not acknowledge SessionStart"
    if runtime in ("codex", "grok"):
        message += f"; review /hooks in this project using the selected {runtime} account"
    raise ValueError(message) from error


def normalize(payload, runtime):
    data = read()
    if data is None:
        return payload
    if payload.get("han_worker"):
        return payload
    if data["backend"] != runtime:
        raise ValueError("worker hook runtime differs from assigned backend")
    input_control = not ambient_shell(payload, data)
    cwd = os.path.realpath(payload.get("cwd") or data["cwd"])
    if input_control and not workspace_path(data, cwd):
        raise ValueError("worker tool cwd escaped its workspace")
    inputs = payload.get("tool_input")
    if input_control and isinstance(inputs, dict):
        for key in ("cwd", "workdir"):
            if inputs.get(key):
                target = os.path.realpath(os.path.join(cwd, inputs[key]))
                if not workspace_path(data, target):
                    raise ValueError("worker tool working directory escaped its workspace")
    if payload.get("hook_event_name") == "SessionStart" and data["phase"] == "work":
        from chef.workers.identity import remember_session, verify_reservation

        # The native listener reports its actual session inside the already
        # bound job. An expected ID is available for Claude/Grok and resumed Codex.
        session = payload.get("session_id")
        if data.get("expectedSession") and session != data["expectedSession"]:
            raise ValueError("native SessionStart differs from the launched worker session")
        if data["owner"].get("lease"):
            verify_reservation(data)
        remember_session(data, session)
    owner = data["owner"]
    actor, session = "chef-" + data["backend"] + "-worker", None
    if owner.get("lease"):
        from chef.workers.identity import attempt_actor, observed_session

        actor = attempt_actor(data)
        if data["phase"] == "work" and input_control:
            session = observed_session(data)
            if payload.get("session_id") != session:
                raise ValueError("native hook session differs from the observed worker")
    return {**payload, "session_id": owner["session"], "han_runtime": owner["runtime"],
            "agent_id": actor, "cwd": cwd, "chef_worker_session": session,
            "han_worker": data}


def project_denial(payload, data, *, supervisor=False):
    """Execute the workspace's fixed policy without passing lease credentials on stdin."""
    from chef.guards.policy import command_denial

    argv = data.get("guard")
    if not argv:
        return ""
    if not isinstance(argv, list) or any(not isinstance(arg, str) or not arg for arg in argv):
        return "invalid managed worker project policy command"
    owner = data["owner"]
    request = {key: value for key, value in payload.items()
               if key not in ("han_worker", "chef_supervisor_edit")}
    if owner.get("lease"):
        from chef.workers import identity

        try:
            if supervisor:
                identity.verify_supervisor_argv(data, request)
            elif request.get("tool_name") in identity.SUPERVISOR_OPERATIONS:
                return "the worker cannot invoke a supervisor-only tool"
            request.update(session_id=owner["session"], agent_id=identity.attempt_actor(data),
                           chef_worker_session=None if supervisor else identity.observed_session(data))
        except (OSError, ValueError) as error:
            return str(error)
    env = None
    if data.get("contextPath"):
        from chef.workers.backends import environment

        profile = data.get("activeProfile")
        env = environment(data["backend"], data["cwd"], {"activeProfile": profile} if profile is not None else None)
        env[ENV] = str(data["contextPath"])
        env.update(workspace_env(data))
    if data.get("pluginRoot"):
        request.setdefault("pluginRoot", data["pluginRoot"])
    transcript = request.get("transcript_path") or request.get("transcriptPath") or data.get("transcriptPath")
    if isinstance(transcript, str) and transcript:
        request["transcript_path"] = transcript
    timeout = PROJECT_LIFECYCLE_TIMEOUT if supervisor and request.get("tool_name") in (
        "ChefWorkerPrepare", "ChefWorkerFinalize") else 45
    return command_denial(argv, request, request.get("cwd") or data["cwd"], env=env, timeout=timeout,
                          messages={"error": "worker policy unavailable: ", "failed": "worker policy failed: ",
                                    "json": "invalid worker policy response", "denied": "worker policy: "})


def project_lifecycle(data, operation):
    if data["owner"].get("lease") and data.get("guard") and data["role"] in ("dev-small", "dev-medium"):
        denied = project_denial({"tool_name": operation, "tool_input": {}, "cwd": data["cwd"]}, data, supervisor=True)
        if denied:
            raise ValueError(denied)


def record_outputs(directory, stdout, stderr):
    atomic_write_text(Path(directory) / "work.stdout.jsonl", stdout or "")
    atomic_write_text(Path(directory) / "work.stderr.log", stderr or "")


def acknowledge(payload, denied):
    from chef.guards.policy import timed_out

    data = payload.get("han_worker")
    inputs = payload.get("tool_input") or {}
    if data and denied and data.get("phase") == "work" and data.get("contextPath") and not timed_out(clear=True):
        from chef.infrastructure.storage import atomic_write_json

        folder = Path(data.get("durablePath") or Path(data["contextPath"]).parent)
        target = folder / "blocked.json"
        previous = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
        command = inputs.get("command", "") if isinstance(inputs, dict) else ""
        paths = blocked_paths(payload)
        same = previous.get("reason") == denied and previous.get("command") == command and previous.get("paths") == paths
        atomic_write_json(target, {"reason": denied, "command": command, "paths": paths,
                                   "count": previous.get("count", 0) + 1 if same else 1})


def chef_controls(payload, data):
    """Recognize only actual Chef entrypoints, never unrelated script names."""
    from chef.guards.commands import control_invocation

    tool = payload.get("tool_name")
    inputs = payload.get("tool_input")
    command = inputs.get("command") if isinstance(inputs, dict) else None
    if tool not in SHELL_TOOLS or not isinstance(command, str):
        return []
    cwd = payload.get("cwd") or data["cwd"]
    effective = os.path.join(cwd, inputs.get("workdir") or inputs.get("cwd") or "")
    issuer = data.get("readOperations", {}).get("entrypoint", {}).get("path")
    trusted = (*CONTROL_ENTRYPOINTS, issuer) if isinstance(issuer, str) else CONTROL_ENTRYPOINTS
    return [(script, arguments) for script, arguments in control_invocation(command, tool)
            if (script in ("han-mission", "chef-mission") and arguments[:1] in (["open"], ["resume"], ["close"]))
            or any(same_literal_path(os.path.join(effective, script), entry) for entry in trusted)]


def ambient_shell(payload, data):
    """A command role's shell is authorized by its host, not the project callback."""
    return (payload.get("tool_name") in SHELL_TOOLS and tool_policy.command_shell(data["role"])
            and not chef_controls(payload, data))


def assigned_file(path, cwd, files):
    return bool(files) and any(same_path(path, os.path.realpath(os.path.join(cwd, item))) for item in files)


def worker_state_denial(path, state, mission, files, cwd):
    """Deny worker writes to parent mission state except assigned unprotected documents."""
    if not state:
        return ""
    if same_path(path, state) or inside_real_root(path, state):
        return "worker cannot change parent mission state"
    if not inside_real_root(state, path):
        return ""
    folder = os.path.join(state, mission) if isinstance(mission, str) and mission else ""
    if (not folder or not inside_real_root(folder, path) or mission_control_file(folder, path)
            or not assigned_file(path, cwd, files)):
        return "worker cannot change parent mission state"
    return ""


def prepare_workspace(data, durable):
    owner = data.get("owner") or {}
    scratch, evidence = owner.get("scratch") or data.get("scratch"), owner.get("evidence") or data.get("evidence")
    if not scratch or not evidence:
        scratch = str(Path(tempfile.mkdtemp(prefix="chef-scratch-")))
        evidence = str(Path(owner.get("state") or durable) / str(owner.get("mission") or "mission")
                       / "workers" / "evidence" / str(owner.get("unit") or data.get("unit")))
        Path(evidence).mkdir(parents=True, exist_ok=True)
    data.update(scratch=scratch, evidence=evidence, durablePath=str(durable))
    return data

def workspace_line(owner):
    scratch, evidence = (owner or {}).get("scratch"), (owner or {}).get("evidence")
    left, right = ((f"{scratch} ({SCRATCH_ENV})", f"{evidence} ({EVIDENCE_ENV})") if scratch and evidence
                   else (SCRATCH_ENV, EVIDENCE_ENV))
    return f"Scratch: {left}. Evidence: {right}."

def workspace_env(data):
    return {name: data[key] for key, name in (("scratch", SCRATCH_ENV), ("evidence", EVIDENCE_ENV)) if data.get(key)}

def clean_scratch(data):
    if (data or {}).get("scratch"):
        shutil.rmtree(data["scratch"], ignore_errors=True)


def workspace_path(data, path):
    return any(root and (same_path(path, root) or inside_real_root(root, path))
               for root in (data.get("cwd"), data.get("scratch"), data.get("evidence")))


def owned_write(data, path):
    if data.get("scratch") and workspace_path({"scratch": data["scratch"]}, path):
        return True
    return bool(data.get("evidence") and tool_policy.can(data["role"], "write")
                and workspace_path({"evidence": data["evidence"]}, path))


def blocked_paths(payload):
    from chef.guards import questions
    from chef.guards.effects import mutation_paths

    data = payload.get("han_worker") or {}
    tool = str(payload.get("tool_name") or "")
    inputs = payload.get("tool_input") or {}
    cwd = payload.get("cwd") or data.get("cwd") or ""
    if tool in SHELL_TOOLS and isinstance(inputs, dict) and isinstance(inputs.get("command"), str):
        writes, trees = mutation_paths(inputs["command"], tool, cwd)
        return [path for path in (*writes, *trees) if path]
    return [os.path.realpath(os.path.join(cwd, target)) for target in questions.tool_targets(payload)]


def write_scope_denial(payload, data):
    from chef.guards.shell import sink_target

    hint = [name + " " + data[key] for key, name in (("scratch", "scratch"), ("evidence", "evidence"))
            if data.get(key) and (key == "scratch" or tool_policy.can(data["role"], "write"))]
    hint = (" Use " + " or ".join(hint) + ".") if hint else ""
    for path in blocked_paths(payload):
        if sink_target(path) or owned_write(data, path):
            continue
        if not tool_policy.can(data["role"], "write"):
            return "read-only worker cannot write files" + hint
        if not inside_real_root(data["cwd"], path):
            return "worker write escaped its workspace" + hint
        relative = Path(os.path.relpath(path, data["cwd"]))
        if any(part.casefold() in (".git", ".chef", ".claude", ".codex", ".grok") for part in relative.parts):
            return "worker cannot change executable policy or repository metadata"
        files = data["owner"].get("files", [])
        denied = worker_state_denial(path, data["owner"]["state"], data["owner"].get("mission"), files, data["cwd"])
        if denied:
            return denied + hint
        if files and not assigned_file(path, data["cwd"], files):
            return "worker write is outside the assigned files" + hint
    return ""


def denial(payload):
    data = payload.get("han_worker")
    if not data:
        return ""
    tool = str(payload.get("tool_name") or "")
    inputs = payload.get("tool_input") or {}
    if data["phase"] != "work":
        return "worker context phase is invalid"
    if ambient_shell(payload, data):
        return write_scope_denial(payload, data)
    # A structured patch may use a native string payload. It is still a
    # structured edit and uses the same scoped target extraction.
    if not isinstance(inputs, dict) and not (tool in tool_policy.PATCH_NAMES and isinstance(inputs, str)):
        return "worker tool input must be an object"
    command = str(inputs.get("command") or "") if isinstance(inputs, dict) else ""
    if data["owner"].get("supervisedVerification") and tool == "ChefVerification":
        return "registered verification runs once through the Chef supervisor"
    if tool in ("Agent", "Task", "spawn_subagent") or tool.endswith("spawn_agent"):
        return "role workers cannot delegate more work"
    if isinstance(inputs, dict) and inputs.get("run_in_background"):
        return "role workers cannot detach background commands"
    from chef.guards.commands import single_control_invocation
    from chef.workers.read_operations import invocation_denial as read_query_denial, native_read_denial

    read_query = read_query_denial(payload)
    if read_query:
        return read_query
    read_scope = native_read_denial(payload)
    if read_scope:
        return read_scope
    control_read = read_query is not None
    controls = chef_controls(payload, data)
    if controls and not control_read:
        from chef.workers.verification import permitted, invocation_denial, control_read_denial

        null_stdin = False
        try:
            invocation = single_control_invocation(command, tool)
        except ValueError as error:
            # Only an owner-bound verifier can opt into POSIX null stdin.
            if data.get("role") != "verifier" or not data.get("owner", {}).get("verification"):
                return str(error)
            try:
                invocation = single_control_invocation(command, tool, allow_stdin_null=True)
                null_stdin = True
            except ValueError as error:
                return str(error)
        if invocation is None or len(controls) != 1:
            return "worker control operation requires one literal Chef invocation"
        script, arguments = invocation
        if not permitted(script, arguments, data):
            if null_stdin:
                return invocation_denial(script, arguments, data)
            from chef.workers.read_operations import read_base

            read_denial = control_read_denial(script, arguments, data, cwd=read_base(payload, data))
            if read_denial is None:
                return invocation_denial(script, arguments, data)
            if read_denial:
                return read_denial
            control_read = True
    allowed = tool_policy.hook_names(
        data["role"], shell=tool_policy.command_shell(data["role"]) or control_read)
    if tool not in allowed:
        return "tool is outside the assigned worker role; the requested operation is not an available read capability"
    return write_scope_denial(payload, data)
