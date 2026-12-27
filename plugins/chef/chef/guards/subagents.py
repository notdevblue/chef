import fnmatch
import json
import os
import re
import sys

from chef.guards import mission as mission_guard
from chef.runtimes.hooks import normalize_payload

SPAWN_TOOLS = {
    "claude": ("Agent", "Task"),
    "grok": ("spawn_subagent", "Task", "Agent"),
    "hermes": ("delegate_task",),
}
CODEX_SPAWN_SUFFIX = "spawn_agent"
TYPE_KEYS = {"claude": "subagent_type", "grok": "subagent_type", "codex": "agent_type", "hermes": "subagent_type"}
DEFAULT_TYPES = {"claude": "general-purpose", "grok": "general-purpose", "codex": "default", "hermes": "general-purpose"}
NON_AGENT_ROLE_KEYS = ("reviewLoopSkill",)
ROLE_DEFAULTS = (
    ("research", "chef:researcher"),
    ("implement", "chef:dev-medium"),
    ("verify", "chef:verifier"),
    ("review", "chef:code-reviewer"),
    ("reviewSmall", "chef:reviewer-small"),
)
LEGACY_NAMES = {
    "chef_researcher": "chef:researcher",
    "chef_developer_small": "chef:dev-small",
    "chef_developer_medium": "chef:dev-medium",
    "chef_verifier": "chef:verifier",
    "chef_code_reviewer": "chef:code-reviewer",
    "chef_reviewer_small": "chef:reviewer-small",
}
GROK_REVIEW_NAMES = {"code-reviewer": "chef:code-reviewer", "chef:reviewer": "chef:code-reviewer"}
OFF_PREFIX = "서브에이전트 허용 목록 꺼짐"


def is_spawn_tool(runtime, tool_name):
    if not isinstance(tool_name, str):
        return False
    if runtime == "codex":
        # Codex 는 도구 이름 앞에 namespace 가 붙음(collaborationspawn_agent)
        return tool_name.endswith(CODEX_SPAWN_SUFFIX)
    return tool_name in SPAWN_TOOLS.get(runtime, SPAWN_TOOLS["claude"])


def parsed_input(payload):
    """(도구 입력 객체, 읽지 못한 이유)."""
    if payload.get("han_runtime") == "grok" and payload.get("toolInputTruncated"):
        return {}, "도구 입력이 잘려 서브에이전트 이름을 판정할 수 없음"
    tool_input = payload.get("tool_input")
    if tool_input is None:
        tool_input = {}
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except ValueError:
            return {}, "도구 입력을 JSON 으로 읽을 수 없어 서브에이전트 이름을 판정할 수 없음"
    if not isinstance(tool_input, dict):
        return {}, "도구 입력이 객체가 아니어서 서브에이전트 이름을 판정할 수 없음"
    return tool_input, ""


def requested_type(payload):
    """(이름, 읽지 못한 이유). 이유가 있으면 이름을 판정할 수 없음."""
    runtime = payload.get("han_runtime", "claude")
    tool_input, unreadable = parsed_input(payload)
    if unreadable:
        return "", unreadable
    keys = (TYPE_KEYS[runtime],) + (("subagentType",) if runtime == "grok" else ())
    for key in keys:
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip(), ""
    return DEFAULT_TYPES[runtime], ""


def allow_patterns(adapter):
    """(패턴 목록 또는 None, 형식 문제). 키가 없으면 (None, "") — 제한 없음."""
    agents = adapter.get("agents")
    if agents is None:
        return None, ""
    if not isinstance(agents, dict):
        return None, "agents 형식 오류: 객체여야 함. 허용 목록을 적용하지 않음"
    allow = agents.get("allow")
    if allow is None:
        return None, ""
    if not isinstance(allow, list) or not all(isinstance(item, str) and item.strip() for item in allow):
        return None, "agents.allow 형식 오류: 빈 값이 없는 문자열 배열이어야 함. 허용 목록을 적용하지 않음"
    return [item.strip() for item in allow], ""


def allows(patterns, name):
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


def role_names(adapter, runtime="claude"):
    """roles 가 가리키는 실제 파견 이름. 없는 역할은 chef 기본 이름, 옛 이름은 현재 이름으로 읽음."""
    roles = adapter.get("roles")
    if not isinstance(roles, dict):
        roles = {}

    def named(key, default):
        value = roles.get(key)
        if isinstance(value, str) and value.strip():
            return LEGACY_NAMES.get(value.strip(), value.strip())
        return default

    names = {}
    for key, default in ROLE_DEFAULTS:
        names[key] = named(key, default)
    if runtime == "claude":
        implement_small_default = names["implement"]
    else:
        implement_small_default = "chef:dev-small"
    names["implementSmall"] = named("implementSmall", implement_small_default)
    names["audit"] = named("audit", names["review"])
    if runtime == "grok":
        names = {
            key: GROK_REVIEW_NAMES.get(value, value) if key in ("review", "audit") else value
            for key, value in names.items()
        }
    custom = [
        value.strip()
        for key, value in roles.items()
        if key not in NON_AGENT_ROLE_KEYS and key not in names and isinstance(value, str) and value.strip()
    ]
    return list(dict.fromkeys([*names.values(), *custom]))


def deny_reason(name, patterns, adapter, runtime="claude"):
    listed = ", ".join(role_names(adapter if isinstance(adapter, dict) else {}, runtime))
    rule = f"허용 패턴: {', '.join(patterns)}. " if patterns is not None else ""
    return (
        f"서브에이전트 '{name}' 은(는) 파견할 수 없음. {rule}"
        f"어댑터 roles 의 이름: {listed}. 허용되는 이름으로 다시 호출할 것. "
        "맞는 역할이 없으면 다른 에이전트로 대신하지 말고 사용자에게 알릴 것"
    )


def aliased_roles(adapter, name):
    """Map an adapter's actual role name back to the logical roles it declares."""
    from chef.roles.bindings import ALIASES

    if not isinstance(adapter, dict) or not isinstance(name, str) or not name.strip():
        return []
    token = name.strip().removeprefix("chef:")
    found = []

    def take(mapping):
        if not isinstance(mapping, dict):
            return
        for key, value in mapping.items():
            if key not in ALIASES or not isinstance(value, str) or not value.strip():
                continue
            if value.strip().removeprefix("chef:") == token:
                found.append(ALIASES[key])

    take(adapter.get("roles"))
    contracts = adapter.get("taskContracts")
    if isinstance(contracts, dict):
        for contract in contracts.values():
            if isinstance(contract, dict):
                take(contract.get("roles"))
    return list(dict.fromkeys(found))


def model_family(value):
    """Agent tool alias for a configured Claude id: claude-sonnet-5-5[1m] -> sonnet."""
    tokens = re.split(r"[^a-z0-9]+", value.strip().lower()) if isinstance(value, str) else []
    found = [token for token in tokens if token in ("opus", "sonnet", "haiku", "fable")]
    return found[0] if len(found) == 1 and tokens[0] in ("claude", found[0]) else ""


def model_runtime(value):
    tokens = re.split(r"[^a-z0-9]+", value.strip().lower()) if isinstance(value, str) else []
    if model_family(value) or (tokens and tokens[0] == "claude"):
        return "claude"
    return {"grok": "grok", "gpt": "codex"}.get(tokens[0] if tokens else "", "")


def host_row_denial(runtime, logical, prepared, passed_model):
    """(code, detail) for one logical role, or None.

    Enabled comes from the initial row. On Claude the Agent tool inherits the parent
    model when ``model`` is omitted, so ("set_model", alias) has the hook pass the
    configured one; a model of another configured stage is kept.
    """
    from chef.workers import role_settings

    try:
        rows = [role_settings.resolve(runtime, logical, prepared=prepared, stage=stage)
                for stage in role_settings.STAGES]
    except role_settings.RoutingError as error:
        return error.code, ""
    if rows[0].get("enabled") is False:
        return "runtime_disabled", ""
    models = [row["model"].strip() for row in rows if isinstance(row.get("model"), str)]
    if runtime != "claude" or not models or "inherit" in models:
        return None
    wanted = list(dict.fromkeys(model_family(model) for model in models))
    if "" in wanted:
        return "model_mismatch", f"{logical} is configured for {models[0]}, which the Agent tool cannot set; dispatch the role"
    if model_family(passed_model) not in wanted:
        return "set_model", wanted[0]
    return None


def mission_dispatch_denial(payload, located):
    """Refuse a native spawn from the session that owns the ACTIVE mission."""
    runtime = payload.get("han_runtime")
    if runtime not in ("claude", "codex", "grok") or not located:
        return None
    try:
        adapter = mission_guard.load_adapter(located.adapter_path, runtime=runtime, project=located.project)
        active = mission_guard.read_active(mission_guard.state_dir_of(located.project, adapter))
        if not mission_guard.participates_in_mission(active, payload):
            return None
    except (mission_guard.GuardOff, OSError, ValueError, TypeError):
        return None
    from chef.workers.dispatch import command
    return command(["dispatch", "<unit>", "--role", "<role>"], runtime)


def spawn_logicals(payload, located):
    """Logical Chef roles for this spawn, or [] when the name is a plain native subagent."""
    runtime = payload.get("han_runtime")
    if runtime not in ("claude", "codex", "grok") or payload.get("han_hermes_worker"):
        return []
    name, unreadable = requested_type(payload)
    if unreadable or not name:
        return []
    if runtime == "grok":
        name = GROK_REVIEW_NAMES.get(name, name)
    token = name if name.startswith("chef:") else "chef:" + name
    from chef.roles import projection
    try:
        return [projection.logical_role(runtime, token)]
    except ValueError:
        pass
    if not located:
        return []
    try:
        adapter = mission_guard.load_adapter(located.adapter_path, runtime=runtime, project=located.project)
    except mission_guard.GuardOff:
        return []
    return aliased_roles(adapter, name)


def host_preference_denial(payload, located):
    """(code, detail) refusing a native Chef role this host must not run as called.

    The pre-tool hook has no mission stage, so enabled uses the initial row.
    A worse priority still allows the spawn when the host runtime is enabled.
    Adapter role names and task-contract role names use the same rows
    as the logical role they declare.
    """
    logicals = spawn_logicals(payload, located)
    if not logicals:
        return None
    runtime = payload.get("han_runtime")
    from chef.workers import role_settings
    try:
        prepared = role_settings.layers(
            located.project if located else None, runtime=runtime,
            adapter_path=str(located.adapter_path) if located else None)
    except role_settings.RoutingError as error:
        return error.code, ""
    passed_model = parsed_input(payload)[0].get("model")
    for logical in logicals:
        denial = host_row_denial(runtime, logical, prepared, passed_model)
        if denial:
            return denial
    return None


def foreign_model_denial(payload, located):
    runtime = payload.get("han_runtime")
    owner = model_runtime(parsed_input(payload)[0].get("model"))
    if (runtime not in ("claude", "codex", "grok") or payload.get("han_hermes_worker")
            or not owner or owner == runtime or spawn_logicals(payload, located)):
        return None
    from chef.workers.dispatch import command
    return "foreign_model", ("This model belongs to another runtime; omit it or run: "
                             + command(["dispatch", "<unit>", "--role", "<role>"], runtime))


def decide(payload):
    payload = normalize_payload(payload)
    if payload.get("han_hermes_worker"):
        from chef.runtimes.hermes.workers import worker_denial
        denied = worker_denial(payload)
        if denied:
            return mission_guard.Outcome(deny=denied)
    outcome = mission_guard.Outcome()
    runtime = payload["han_runtime"]
    if not is_spawn_tool(runtime, payload.get("tool_name")):
        return outcome
    located = mission_guard.locate_adapter(payload)
    if line := mission_dispatch_denial(payload, located):
        outcome.code = "mission_dispatch"
        outcome.deny = line
        return outcome
    denial, detail = host_preference_denial(payload, located) or (None, "")
    if denial == "set_model":
        outcome.updated_input = {**parsed_input(payload)[0], "model": detail}
    elif denial:
        name, _ = requested_type(payload)
        outcome.code = denial
        if detail:
            outcome.deny = detail
        elif denial == "runtime_disabled":
            from chef.roles import projection
            from chef.workers.dispatch import command
            token = name if isinstance(name, str) and name.startswith("chef:") else "chef:" + str(name or "")
            try:
                role = projection.logical_role(runtime, token)
            except ValueError:
                role = "<role>"
            line = command(["dispatch", "<unit>", "--role", role], runtime)
            outcome.deny = "Dispatch works outside a mission; run this instead of a plain subagent: " + line
        else:
            adapter = {}
            if located:
                try:
                    adapter = mission_guard.load_adapter(located.adapter_path, runtime=runtime, project=located.project)
                except mission_guard.GuardOff:
                    adapter = {}
            outcome.deny = deny_reason(name, None, adapter, runtime)
        return outcome
    if denied := foreign_model_denial(payload, located):
        outcome.code, outcome.deny = denied
        return outcome
    if not located:
        return outcome
    problems = []
    adapter = mission_guard.load_adapter(located.adapter_path, problems, runtime=runtime, project=located.project)
    patterns, problem = allow_patterns(adapter)
    if problem:
        outcome.messages.append(f"{OFF_PREFIX}: {problem}")
        return outcome
    if patterns is None:
        return outcome
    outcome.messages.extend(problems)
    name, unreadable = requested_type(payload)
    if unreadable:
        outcome.messages.append(f"{OFF_PREFIX}: {unreadable}")
    elif not allows(patterns, name):
        outcome.deny = deny_reason(name, patterns, adapter, runtime)
    return outcome


def render_output(outcome):
    output = {}
    if outcome.messages:
        output["systemMessage"] = " / ".join(outcome.messages)
    if outcome.deny:
        specific = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": outcome.deny,
        }
        if outcome.code:
            specific["errorCode"] = outcome.code
        output["hookSpecificOutput"] = specific
    elif outcome.updated_input:
        # updatedInput replaces the whole input; deny and ask rules still apply to it.
        output["hookSpecificOutput"] = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": "chef role model from config: " + outcome.updated_input["model"],
            "updatedInput": outcome.updated_input,
        }
    return output


def main(runtime=""):
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        payload = payload if isinstance(payload, dict) else {}
        outcome = decide(normalize_payload(payload, runtime))
    except mission_guard.GuardOff as e:
        outcome = mission_guard.Outcome(messages=[f"{OFF_PREFIX}: {e}"])
    except Exception as e:  # 허용 목록 오류로 도구를 막지 않음
        outcome = mission_guard.Outcome(messages=[f"{OFF_PREFIX}: 내부 오류 ({e})"])
    if os.environ.get("CHEF_HERMES_WORKER") and outcome.messages:
        outcome.deny = "Codex 워커 역할 가드 확인 실패"
    output = render_output(outcome)
    if output:
        sys.stdout.write(json.dumps(output, ensure_ascii=True))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
