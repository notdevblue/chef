"""The global file is the sole model authority; templates only initialize it."""

import copy
import json

from chef.infrastructure import user_config
from chef.locations import PLUGIN_ROOT

RUNTIMES = ("claude", "codex", "grok")
ROLES = ("researcher", "dev-small", "dev-medium", "verifier", "code-reviewer", "reviewer-small")
STAGES = ("initial", "followup", "escalated")
LEGACY_KEYS = tuple(runtime + "Roles" for runtime in RUNTIMES)
FIELDS = ("model", "effort")
EFFORTS = {
    "claude": {"inherit", "low", "medium", "high", "max"},
    "codex": {"inherit", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"},
    "grok": {"inherit", "low", "medium", "high"},
}


def template_path():
    return PLUGIN_ROOT / "templates/user-config.json"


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


def validate_role(runtime, config, label, *, stage=False):
    if not isinstance(config, dict) or set(config) - ({"model", "effort"} if stage else {"model", "effort", "stages"}):
        raise ValueError(f"{label} accepts model, effort and optional stages only")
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
    workers = result.setdefault("workers", {})
    roles = role_entries(workers, version)
    for key in LEGACY_KEYS:
        workers.pop(key, None)
    result["configVersion"] = user_config.CONFIG_VERSION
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


def layers(project=None, request=None):
    if request and any(key in request for key in ("roles", *LEGACY_KEYS)):
        raise ValueError(f"Set model and effort only in {user_config.path()}, not worker requests")
    value = ensure_global()["config"]
    return [(str(user_config.path()), value["workers"])]


def resolve(runtime, role, *, project=None, request=None, definition=None, stage="initial", prepared=None):
    if runtime not in RUNTIMES or role not in ROLES or stage not in STAGES:
        raise ValueError("invalid runtime, role or model-selection stage")
    selected = layers(project, request) if prepared is None else prepared
    result = {"sources": {}}
    for source, workers in selected:
        config = workers["roles"][role][runtime]
        for values, origin in ((config, source), (config.get("stages", {}).get(stage, {}), source + ":stages." + stage)):
            for key in FIELDS:
                if key in values:
                    result[key] = values[key]
                    result["sources"][key] = origin
    if not {"model", "effort"} <= set(result):
        raise ValueError("Global role settings are incomplete; run chef doctor")
    return result
