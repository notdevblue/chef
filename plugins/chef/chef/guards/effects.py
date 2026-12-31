"""Static shell effects for core hooks and optional project policies."""

from dataclasses import dataclass
import os
import re
import shutil
import tempfile
from pathlib import Path

from chef.guards import questions, shell
from chef.guards.shell import sink_target
from chef.guards.commands import classify_p4, control_invocation, single_command_tokens
from chef.guards.p4 import p4_invocation, p4c_as_p4
from chef.infrastructure.paths import inside_real_root, same_path
from chef.roles import tool_policy


@dataclass(frozen=True)
class ShellEffects:
    scopes: tuple[tuple[str, ...], ...] | None
    fragments: tuple[str, ...]
    writes: tuple[str, ...]
    subtrees: tuple[str, ...]
    explicit_paths: tuple[str, ...]
    perforce: bool
    perforce_changes: bool
    control: bool


def _literal_stages(command, tool):
    # Preserve positions while finding pipes outside quoted arguments. The
    # literal parser validates every stage before it can grant any scope.
    masked = re.sub(shell.QUOTED_TEXT, lambda match: ' ' * len(match[0]), command)
    stages, start = [], 0
    ends = [match.start() for match in re.finditer(r'\|', masked)]
    for end in (*ends, len(command)):
        stage = command[start:end].strip()
        if end != len(command):
            stage = re.sub(r'\s+2>&1$', '', stage)
        try:
            stages.append(tuple(single_command_tokens(stage, tool)))
        except ValueError:
            return None
        start = end + 1
    return tuple(stages)


def _explicit_paths(stages):
    for stage in stages or ():
        for arg in stage[1:]:
            for field in arg.split(';') if '=' in arg else (arg,):
                if '=' in field:
                    field = field.rsplit('=', 1)[1]
                if not field.startswith('-') and ('/' in field or '\\' in field):
                    yield field


def mutation_paths(command, tool, cwd):
    """Resolve supported explicit shell writes. Executable internals are opaque."""
    writes, trees = questions.shell_targets(command, tool, str(cwd), shell)
    return [path for path in writes if not sink_target(path)], [path for path in trees if not sink_target(path)]


def analyze_shell(command, tool, cwd):
    """Report evidence only. Project-specific authority is a caller decision."""
    scopes = _literal_stages(command, tool)
    fragments = shell.command_fragments(command, tool)
    writes, subtrees = mutation_paths(command, tool, cwd)
    p4 = [invocation for item in fragments if (invocation := p4_invocation(p4c_as_p4(item) or item))]
    return ShellEffects(scopes, tuple(fragments), tuple(dict.fromkeys(writes)),
                        tuple(dict.fromkeys(subtrees)), tuple(dict.fromkeys(_explicit_paths(scopes))),
                        bool(p4), any(classify_p4(verb, args) != "read" for _, verb, args in p4),
                        bool(control_invocation(command, tool)))


SCRATCH_ENV = "CHEF_WORKER_SCRATCH"
EVIDENCE_ENV = "CHEF_WORKER_EVIDENCE"


def timeout_denial(reason):
    text = str(reason or "").casefold()
    return "timeout" in text or "timed out" in text


def blocked_paths(payload, shell_tools):
    data = payload.get("han_worker") or {}
    tool = str(payload.get("tool_name") or "")
    inputs = payload.get("tool_input") or {}
    cwd = payload.get("cwd") or data.get("cwd") or ""
    if tool in shell_tools and isinstance(inputs, dict) and isinstance(inputs.get("command"), str):
        writes, trees = mutation_paths(inputs["command"], tool, cwd)
        return [path for path in (*writes, *trees) if path]
    return [os.path.realpath(os.path.join(cwd, target)) for target in questions.tool_targets(payload)]


def workspace_path(data, path):
    roots = [data.get("cwd"), data.get("scratch"), data.get("evidence")]
    return any(root and (same_path(path, root) or inside_real_root(root, path)) for root in roots)


def owned_write(data, path):
    scratch, evidence = data.get("scratch"), data.get("evidence")
    if scratch and (same_path(path, scratch) or inside_real_root(scratch, path)):
        return True
    return bool(evidence and tool_policy.can(data["role"], "write")
                and (same_path(path, evidence) or inside_real_root(evidence, path)))


def scope_hint(data):
    parts = [name + " " + data[key] for key, name in (("scratch", "scratch"), ("evidence", "evidence"))
             if data.get(key) and (key == "scratch" or tool_policy.can(data["role"], "write"))]
    return (" Use " + " or ".join(parts) + ".") if parts else ""


def write_scope_denial(payload, data, state_denial, assigned):
    hint = scope_hint(data)
    for path in blocked_paths(payload, tool_policy.SHELL_NAMES):
        if sink_target(path) or owned_write(data, path):
            continue
        if not tool_policy.can(data["role"], "write"):
            return "read-only worker cannot write files" + hint
        if not inside_real_root(data["cwd"], path):
            return "worker write escaped its workspace" + hint
        relative = Path(os.path.relpath(path, data["cwd"]))
        if any(part.casefold() in (".git", ".chef", ".claude", ".codex", ".grok") for part in relative.parts):
            return "worker cannot change executable policy or repository metadata"
        owner = data["owner"]
        files = owner.get("files", [])
        denied = state_denial(path, owner["state"], owner.get("mission"), files, data["cwd"])
        if denied:
            return denied + hint
        if files and not assigned(path, data["cwd"], files):
            return "worker write is outside the assigned files" + hint
    return ""


def prepare_workspace(data, durable):
    scratch = Path(tempfile.mkdtemp(prefix="chef-scratch-"))
    data["scratch"] = str(scratch)
    owner = data.get("owner") or {}
    evidence = (Path(owner.get("state") or durable) / str(owner.get("mission") or "mission")
                / "workers" / "evidence" / str(owner.get("unit") or "unit"))
    evidence.mkdir(parents=True, exist_ok=True)
    data.update(evidence=str(evidence), durablePath=str(durable))
    return data


def workspace_env(data):
    return {name: data[key] for key, name in (("scratch", SCRATCH_ENV), ("evidence", EVIDENCE_ENV)) if data.get(key)}


def clean_scratch(data):
    if (data or {}).get("scratch"):
        shutil.rmtree(data["scratch"], ignore_errors=True)
