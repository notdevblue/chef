"""Native Claude role spawns must name their configured model.

Claude's Agent tool inherits the parent session's model when ``model`` is omitted,
so a Chef role configured for a lighter model would silently run on the parent's.
"""
import json
import re

from chef.guards import mission as mission_guard
from chef.guards.subagents import aliased_roles, requested_type


CLAUDE_MODEL_FAMILIES = ("opus", "sonnet", "haiku", "fable")


def model_family(value):
    """Claude Agent model alias for a configured id, e.g. claude-sonnet-5-5[1m] -> sonnet."""
    if not isinstance(value, str):
        return ""
    tokens = re.split(r"[^a-z0-9]+", value.strip().lower())
    if tokens and (tokens[0] == "claude" or tokens[0] in CLAUDE_MODEL_FAMILIES):
        found = [token for token in tokens if token in CLAUDE_MODEL_FAMILIES]
        if len(found) == 1:
            return found[0]
    return ""


def logical_roles(payload, located):
    runtime = payload.get("han_runtime")
    name, unreadable = requested_type(payload)
    if unreadable or not name:
        return []
    from chef.roles import projection

    token = name if name.startswith("chef:") else "chef:" + name
    try:
        logical = projection.logical_role(runtime, token)
    except ValueError:
        logical = None
    if logical is not None:
        return [logical]
    if not located:
        return []
    try:
        adapter = mission_guard.load_adapter(located.adapter_path, runtime=runtime, project=located.project)
    except mission_guard.GuardOff:
        return []
    return aliased_roles(adapter, name)


def model_denial(payload, located):
    """Refuse a native Claude role spawn that would inherit a model other than its configured one.

    The Agent tool inherits the parent model when ``model`` is omitted, so a Chef role
    configured for another model must name it. A configured id the Agent tool cannot
    express is routed to dispatch instead.
    """
    if payload.get("han_runtime") != "claude":
        return None
    from chef.workers import role_settings

    tool_input = payload.get("tool_input")
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except ValueError:
            return None  # requested_type already reports an unreadable input
    if not isinstance(tool_input, dict):
        return None
    passed = model_family(tool_input.get("model"))
    roles = logical_roles(payload, located)
    if not roles:
        return None
    try:
        prepared = role_settings.layers(
            located.project if located else None,
            runtime="claude",
            adapter_path=str(located.adapter_path) if located else None,
        )
    except (role_settings.RoutingError, ValueError, OSError):
        return None
    for logical in roles:
        try:
            # Any stage's model is acceptable: the hook does not know the review stage.
            configured = [
                role_settings.resolve("claude", logical, prepared=prepared, stage=stage).get("model")
                for stage in role_settings.STAGES
            ]
        except (role_settings.RoutingError, ValueError, OSError):
            continue
        configured = [value.strip() for value in configured if isinstance(value, str) and value.strip()]
        if not configured or "inherit" in configured:
            continue
        wanted = list(dict.fromkeys(model_family(value) for value in configured))
        if "" in wanted:
            return f"{logical} is configured for {configured[0]}, which the Agent tool cannot set; dispatch the role"
        if passed not in wanted:
            got = f"model {passed}" if passed else "no model (it would inherit this session's model)"
            return (
                f"{logical} is configured for {configured[0]}; this call passed {got}. "
                f"Call again with model: \"{wanted[0]}\", or dispatch the role"
            )
    return None
