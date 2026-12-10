"""The global file is the sole model authority; templates only initialize it."""

import copy
import json
from pathlib import Path

from chef.infrastructure import user_config
from chef.locations import PLUGIN_ROOT

RUNTIMES = ("claude", "codex", "grok")
ROLES = ("researcher", "dev-small", "dev-medium", "verifier", "code-reviewer", "reviewer-small")
STAGES = ("initial", "followup", "escalated")
LEGACY_KEYS = tuple(runtime + "Roles" for runtime in RUNTIMES)
FIELDS = ("model", "effort")
PREFERENCE_FIELDS = ("enabled", "priority")
OVERLAY_FIELDS = FIELDS + PREFERENCE_FIELDS
EFFORTS = {
    "claude": {"inherit", "low", "medium", "high", "max"},
    "codex": {"inherit", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"},
    "grok": {"inherit", "low", "medium", "high"},
}


class RoutingError(ValueError):
    def __init__(self, code, retry_after=None, unavailable=None):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after
        self.unavailable = unavailable


def template_path():
    return PLUGIN_ROOT / "templates/user-config.json"


def fragment_row(workers, role, runtime):
    roles = workers.get("roles") if isinstance(workers, dict) else None
    entries = roles.get(role) if isinstance(roles, dict) else None
    config = entries.get(runtime) if isinstance(entries, dict) else None
    return config if isinstance(config, dict) else {}


def role_entries(workers, version):
    if not isinstance(workers, dict):
        raise ValueError("workers must be an object")
    legacy = version == user_config.LEGACY_VERSION or any(key in workers for key in LEGACY_KEYS)
    if legacy and ("roles" in workers or version == user_config.CONFIG_VERSION):
        raise ValueError("Do not mix workers.roles and legacy per-runtime role settings or config versions")
    if not legacy:
        return workers.get("roles", {})
    entries = {}
    for runtime, key in zip(RUNTIMES, LEGACY_KEYS):
        roles = workers.get(key, {})
        if not isinstance(roles, dict) or set(roles) - set(ROLES):
            raise ValueError(f"workers.{key} must map canonical Chef role names to settings")
        for role, config in roles.items():
            entries.setdefault(role, {})[runtime] = config
    return {role: entries[role] for role in ROLES if role in entries}


def validate_preference(config):
    if "enabled" in config and type(config["enabled"]) is not bool:
        raise RoutingError("routing_invalid")
    priority = config.get("priority", 100)
    if "priority" in config and (type(priority) is not int or not 0 <= priority <= 1000000):
        raise RoutingError("routing_invalid")


def validate_role(runtime, config, label, *, stage=False):
    allowed = set(OVERLAY_FIELDS) if stage else set(OVERLAY_FIELDS) | {"stages"}
    if not isinstance(config, dict) or set(config) - allowed:
        fields = "model, effort, enabled and priority" if stage else "model, effort, enabled, priority and optional stages"
        raise ValueError(f"{label} accepts {fields} only")
    validate_preference(config)
    for name in FIELDS:
        if name in config:
            value = config[name]
            if (not isinstance(value, str) or not value.strip() or value != value.strip()
                    or any(char in value for char in "\x00\r\n")):
                raise ValueError(f"{label}.{name} must be a nonempty single-line string")
            if name == "effort" and value not in EFFORTS[runtime]:
                raise ValueError(f"{label}.effort is not supported by {runtime}")
    if "stages" in config:
        stages = config["stages"]
        if not isinstance(stages, dict) or set(stages) - set(STAGES):
            raise ValueError(f"{label}.stages accepts initial, followup and escalated only")
        for name, value in stages.items():
            validate_role(runtime, value, f"{label}.stages.{name}", stage=True)


def complete_roles(roles):
    return set(roles) == set(ROLES) and all(
        set(entries) == set(RUNTIMES) and all(all(key in config for key in FIELDS) for config in entries.values())
        for entries in roles.values())


def validate_config(value, *, complete=True):
    roles = role_entries(value.get("workers", {}), user_config.version_of(value))
    if not isinstance(roles, dict) or set(roles) - set(ROLES):
        raise ValueError("workers.roles must map canonical Chef role names to settings")
    for role, entries in roles.items():
        if not isinstance(entries, dict) or set(entries) - set(RUNTIMES):
            raise ValueError(f"workers.roles.{role} must map Claude, Codex and Grok runtime names to settings")
        for runtime, config in entries.items():
            validate_role(runtime, config, f"workers.roles.{role}.{runtime}")
    if complete and not complete_roles(roles):
        raise ValueError("Global role settings are incomplete; run chef doctor")


def initial_config():
    value = json.loads(template_path().read_text(encoding="utf-8"))
    validate_config(value)
    return value


def initialize(current):
    result = copy.deepcopy(current)
    version = user_config.version_of(result)
    result["configVersion"] = user_config.CONFIG_VERSION
    workers = result.setdefault("workers", {})
    roles = role_entries(workers, version)
    for key in LEGACY_KEYS:
        workers.pop(key, None)
    if version is not None and complete_roles(roles):
        # For v1 this is a pure transpose. A removed optional stage stays removed.
        workers["roles"] = roles
        return result

    defaults = initial_config()["workers"]["roles"]
    workers["roles"] = defaults
    for role, entries in roles.items():
        for runtime, selected in entries.items():
            fallback = defaults[role][runtime]
            if version is None:
                # Before v1, a base override masked lower-layer stage defaults.
                for stage, fields in fallback.get("stages", {}).items():
                    target = selected.setdefault("stages", {}).setdefault(stage, {})
                    for key, value in fields.items():
                        target.setdefault(key, selected.get(key, value))
            defaults[role][runtime] = {**{key: fallback[key] for key in FIELDS}, **selected}
    return result


def read_only_config(current):
    version = user_config.version_of(current)
    validate_config(current, complete=version is not None)
    return current if version == user_config.CONFIG_VERSION else initialize(current)


def ensure_global(*, repair=False):
    return user_config.ensure(initialize, validate_config, repair=repair)


def validate_preference_fragment(workers):
    if not isinstance(workers, dict) or "roles" not in workers:
        return
    roles = workers["roles"]
    if not isinstance(roles, dict) or set(roles) - set(ROLES):
        raise RoutingError("routing_invalid")
    for entries in roles.values():
        if not isinstance(entries, dict) or set(entries) - set(RUNTIMES):
            raise RoutingError("routing_invalid")
        for config in entries.values():
            if not isinstance(config, dict) or set(config) - {"enabled", "priority", "stages"}:
                raise RoutingError("routing_invalid")
            validate_preference(config)
            stages = config.get("stages", {})
            if "stages" in config and (not isinstance(stages, dict) or set(stages) - set(STAGES)):
                raise RoutingError("routing_invalid")
            for value in stages.values() if isinstance(stages, dict) else ():
                if not isinstance(value, dict) or set(value) - {"enabled", "priority"}:
                    raise RoutingError("routing_invalid")
                validate_preference(value)


def _file_layer(path, runtime, source_name):
    from chef.guards.adapters import file_overlay

    text = path.read_text(encoding="utf-8-sig")
    value = json.loads(text)
    if not isinstance(value, dict):
        raise RoutingError("routing_invalid")
    overlaid = file_overlay(value, runtime, source_name)
    workers = overlaid.get("workers", {})
    if not isinstance(workers, dict):
        raise RoutingError("routing_invalid")
    validate_preference_fragment(workers)
    return str(path), workers


def layers(project=None, request=None, *, runtime=None, adapter_path=None):
    if request and any(key in request for key in ("roles", *LEGACY_KEYS)):
        raise ValueError(f"Set model and effort only in {user_config.path()}, not worker requests")
    value = ensure_global()["config"]
    selected = [(str(user_config.path()), value["workers"])]
    if not isinstance(project, str) or runtime not in RUNTIMES:
        return selected
    path = adapter_path
    if path is None:
        from chef.infrastructure import configuration
        from chef.infrastructure.errors import UsageError

        try:
            path = configuration.locate(project, runtime).adapter_path
        except (OSError, UsageError):
            return selected
    adapter = Path(path)
    if adapter.is_file():
        selected.append(_file_layer(adapter, runtime, "adapter.json"))
    local = adapter.parent / "local.json"
    if local.is_file():
        selected.append(_file_layer(local, runtime, "local.json"))
    return selected


def resolve(runtime, role, *, project=None, request=None, definition=None, stage="initial", prepared=None):
    if runtime not in RUNTIMES or role not in ROLES or stage not in STAGES:
        raise ValueError("invalid runtime, role or model-selection stage")
    selected = layers(project, request, runtime=runtime) if prepared is None else prepared
    result = {"sources": {}}
    for index, (source, workers) in enumerate(selected):
        config = workers["roles"][role][runtime] if index == 0 else fragment_row(workers, role, runtime)
        stage_row = config.get("stages", {}).get(stage, {}) if isinstance(config.get("stages", {}), dict) else {}
        for values, origin in ((config, source), (stage_row, source + ":stages." + stage)):
            if not isinstance(values, dict):
                continue
            for key in OVERLAY_FIELDS:
                if key in values:
                    result[key] = values[key]
                    result["sources"][key] = origin
    if "enabled" not in result:
        result["enabled"] = True
        result["sources"]["enabled"] = "default"
    if "priority" not in result:
        result["priority"] = 100
        result["sources"]["priority"] = "default"
    if not {"model", "effort"} <= set(result):
        raise ValueError("Global role settings are incomplete; run chef doctor")
    return result


def enabled_policy(resolved, role, prepared, stage):
    """Drop disabled runtimes from an already resolved service policy."""
    table = {runtime: resolve(runtime, role, stage=stage, prepared=prepared) for runtime in RUNTIMES}
    if not any(row["enabled"] for row in table.values()):
        raise RoutingError("routing_invalid")
    pinned = resolved.get("roleRouting", {}).get(role, {}).get("runtime", "auto")
    if pinned not in ("auto", None) and not table[pinned]["enabled"]:
        raise RoutingError("routing_conflict")
    allowed = list(resolved["allowedRuntimes"])
    if resolved.get("mode") != "auto" and len(allowed) == 1 and not table[allowed[0]]["enabled"]:
        raise RoutingError("routing_conflict")
    allowed = [runtime for runtime in allowed if table[runtime]["enabled"]]
    if not allowed:
        raise RoutingError("routing_conflict")
    result = {**resolved, "allowedRuntimes": allowed}
    if "profiles" in resolved:
        names = [name for name in resolved["allowedProfiles"] if resolved["profiles"][name]["runtime"] in allowed]
        if not names:
            raise RoutingError("routing_conflict")
        result["allowedProfiles"] = names
    return result, table
