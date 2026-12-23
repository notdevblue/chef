"""Compile role artifacts and reuse a matching published generation."""

import json

from chef.health import managed
from chef.roles import bindings
from chef.workers import admission, backends, policy, preflight, role_settings


def compile_roles(adapter, project, prepared, owner_runtime, roles=None, stage="initial", request=None):
    from chef.health.service import state_directory

    adapter = bindings.request_adapter(adapter, request)
    outputs, projections, source_paths = {}, {}, {}
    targets = {}
    for logical in bindings.ROLES if roles is None else roles:
        resolved, _ = role_settings.enabled_policy(
            policy.resolve(request or {}, adapter.get("workers", {}), owner_runtime=owner_runtime,
                           role=logical, global_workers=prepared[0][1]),
            logical, prepared, stage)
        selected = ({resolved["profiles"][name]["runtime"] for name in resolved["allowedProfiles"]}
                    if "profiles" in resolved else resolved["allowedRuntimes"])
        for runtime in selected:
            targets.setdefault(runtime, []).append(logical)
    for runtime, roles in targets.items():
        projections[runtime] = {}
        try:
            settings = bindings.settings(adapter, project, runtimes=(runtime,))
        except (ValueError, TypeError):
            continue
        for logical in roles:
            try:
                path, _ = backends.definition_path(runtime, logical, settings)
                raw = managed.snapshot(path)
                if raw is None:
                    raise ValueError("role source disappeared")
                original = raw.decode("utf-8").replace("\r\n", "\n")
                backends.parse_definition(runtime, original)
            except (OSError, ValueError, KeyError, TypeError):
                continue  # Effective routing determines whether this definition is required.
            content = original.encode("utf-8")
            extension = ".toml" if runtime == "codex" else ".md"
            key = managed.digest((str(path) + "\0").encode() + content)
            target = state_directory(project) / "roles" / runtime / (key + extension)
            outputs[target] = content
            projections[runtime][logical] = str(target)
            source_paths[path] = raw
    return outputs, projections, source_paths


def hot_roles(project, runtime, adapter, prepared, roles, stage, request, result):
    """Return a healthy result when compiled artifacts and generation already match."""
    from chef.health.service import state_directory, watch
    from chef.infrastructure import user_config

    try:
        admission.check_uncertain(project)
        rows = preflight.inspect(adapter, runtime, project=project, global_workers=prepared[0][1], roles=roles,
                                 request=request, prepared=prepared, stage=stage)
        rows.extend({"level": level, "text": text} for level, text in preflight.read_only_source_rows(adapter.get("workers", {})))
        if any(row["level"] == "FAIL" for row in rows):
            return None
        global_bytes = managed.snapshot(user_config.path())
        if global_bytes is None or json.loads(global_bytes).get("workers", {}) != prepared[0][1]:
            return None
        outputs, projections, expected = compile_roles(adapter, project, prepared, runtime, roles, stage, request)
        expected[user_config.path()] = global_bytes
        scope = managed.digest(managed.json_bytes([runtime, sorted(roles or bindings.ROLES), stage]))[:16]
        if not managed.published(state_directory(project) / "generations" / scope, "chef-roles-v1", outputs):
            return None
        session = (request or {}).get("ownerSession")
        pending = json.loads(managed.snapshot(state_directory(project) / ("reload-" + runtime + ".json")) or b"{}")
        watched = [str(path) for path in expected if path != user_config.path()]
        watched.extend(str(path) for path in outputs)
        return {**result, "checks": rows, "generation": {"status": "healthy", "changed": [], "conflicts": [], "overrides": {}},
                "roleDefinitions": projections, "sourceDefinitions": adapter.get("workers", {}).get("roleDefinitions", {}),
                "status": "healthy", "reloadRequired": bool(session and pending.get("session") == session),
                "_watch": watch(dict.fromkeys(watched)) if watched else {}}
    except (OSError, ValueError, TypeError, managed.Conflict):
        return None
