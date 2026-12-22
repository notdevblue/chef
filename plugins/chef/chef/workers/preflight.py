"""Static role definition checks using the dispatcher's effective routing policy.

This does not authenticate accounts, inspect a running host, or dispatch work.
Project-specific generators and repair authorities are outside this module.
"""

import glob
import os

from chef.guards import subagents
from chef.infrastructure import user_config
from chef.workers import backends, policy, role_settings


def custom_definition(runtime, role, settings):
    actual = backends.project_role(role, settings).removeprefix("chef:")
    selected = settings.get("roleDefinitions", {})
    roles = selected.get(runtime, {}) if isinstance(selected, dict) else {}
    return roles.get(actual) if isinstance(roles, dict) else None


def definition(runtime, role, settings, adapter=None, project=None):
    try:
        path, _ = backends.definition_path(runtime, role, settings)
    except ValueError:
        custom = custom_definition(runtime, role, settings)
        if adapter is not None and backends.bindings.deferred_template(custom, adapter, project):
            return custom
        raise
    body = backends.read_definition(runtime, path)["instructions"]
    if not isinstance(body, str) or not body.strip() or "\x00" in body:
        raise ValueError("worker role instructions must be nonempty text")
    return str(path)


def inspect(adapter, owner_runtime, *, project=None, global_workers=None, roles=None, request=None,
            prepared=None, stage="initial"):
    """Report required routes separately from unused definitions in one config snapshot."""
    if global_workers is None:
        global_workers = user_config.read().get("workers", {})
    adapter = backends.bindings.request_adapter(adapter, request)
    workers = adapter.get("workers", {})
    if not isinstance(workers, dict):
        raise ValueError("workers must be an object")
    settings = {**workers, "projectRoles": adapter.get("roles", {})}
    definitions = settings.get("roleDefinitions", {})
    if not isinstance(definitions, dict):
        raise ValueError("workers.roleDefinitions must be an object")
    patterns, problem = subagents.allow_patterns(adapter)
    if problem:
        raise ValueError(problem)
    rows, checked, active = [], set(), set()
    for role in backends.ROLES if roles is None else roles:
        actual = backends.project_role(role, settings)
        if patterns is not None and not subagents.allows(patterns, actual):
            rows.append({"level": "OK", "text": actual + ": excluded by agents.allow; definitions not checked"})
            continue
        resolved = policy.resolve(request or {}, workers, owner_runtime=owner_runtime, role=role, global_workers=global_workers)
        if prepared is not None:
            resolved, _ = role_settings.enabled_policy(resolved, role, prepared, stage)
        if "profiles" in resolved:
            targets = list(dict.fromkeys(resolved["profiles"][name]["runtime"] for name in resolved["allowedProfiles"]))
        else:
            targets = resolved["allowedRuntimes"]
        active.update(targets)
        successes, failures = [], []
        for runtime in targets:
            checked.add((runtime, actual.removeprefix("chef:")))
            try:
                selected = backends.bindings.settings(adapter, project, runtimes=(runtime,))
                successes.append(runtime + ": " + definition(runtime, role, selected, adapter, project))
            except (OSError, ValueError, KeyError, TypeError) as error:
                failures.append(runtime + ": " + str(error))
        native_unknown = (not successes and owner_runtime in targets and "profiles" not in resolved
                          and backends.native_observation_supported(actual))
        if native_unknown:
            failures.append("native role registration/settings require observation from the running host")
        level = "FAIL" if not successes and not native_unknown else "WARN" if failures else "OK"
        rows.append({"level": level, "text": actual + ": " + "; ".join(successes + failures)})
    if roles is not None:
        return rows
    for runtime, roles in definitions.items():
        if runtime not in active:
            rows.append({"level": "OK", "text": runtime + ": not selected by effective routing; definitions not checked"})
            continue
        if not isinstance(roles, dict):
            continue  # Required roles already report the shared resolver's error.
        for alias in roles:
            if (runtime, alias) in checked:
                continue
            try:
                if isinstance(alias, str) and alias.startswith("chef:"):
                    raise ValueError("definition keys use the name without the chef: prefix")
                selected = backends.bindings.settings(adapter, project, runtimes=(runtime,))
                path = definition(runtime, "researcher", {**selected, "projectRoles": {"research": alias}},
                                  adapter, project)
                rows.append({"level": "OK", "text": runtime + "/" + str(alias) + ": unused definition: " + path})
            except (OSError, ValueError, KeyError, TypeError) as error:
                rows.append({"level": "WARN", "text": runtime + "/" + str(alias) + ": unused definition: " + str(error)})
    return rows


def expand_roots(roots):
    for root in roots:
        if any(ch in root for ch in "*?["):
            yield from sorted(path for path in glob.glob(root) if os.path.isdir(path))
        else:
            yield root


def read_only_source_rows(settings):
    from chef.infrastructure.paths import read_only_paths

    value = (settings or {}).get("readOnlySources")
    if value in (None, {}, []):
        return []
    rows = []
    if isinstance(value, dict):
        rows.append(("WARN", "workers.readOnlySources uses a legacy path/hash map; hashes are ignored"))
    try:
        read_only_paths(value)
    except (OSError, ValueError, TypeError) as error:
        return [("FAIL", str(error))]
    for path in (value if isinstance(value, list) else value):
        if isinstance(path, str) and not os.path.exists(path):
            rows.append(("WARN", "workers.readOnlySources path is missing: " + path))
    return rows


def check_worker_roles(report, name, adapter, roots, runtime):
    """Inspect static definitions for effective routes; no authentication or dispatch."""
    try:
        if runtime in ("claude", "codex", "grok"):
            from chef.health import service as health

            report.add("OK", "worker-roles", f"{name}: static definitions only; login, running host and execution not checked")
            existing = [root for root in expand_roots(roots) if os.path.isdir(root)]
            for root in existing or [os.getcwd()]:
                checked = health.run(root, runtime, adapter=adapter, materialize=False, providers=False)
                for row in checked["checks"]:
                    report.add(row["level"], "worker-roles", f"{name}: {row['text']}")
        elif runtime == "hermes":
            from chef.runtimes.hermes import contracts, workers

            backend = workers.backend_for(adapter)
            settings = adapter.get("workers", {})
            for level, text in read_only_source_rows(settings):
                report.add(level, "worker-roles", f"{name}: {text}")
            if backend == "hermes":
                if "roleContracts" in settings and not isinstance(settings["roleContracts"], dict):
                    raise ValueError("workers.roleContracts must be an object")
                contracts.PathGrants(settings.get("readOnlySources"))
            if backend == "hermes" and (settings.get("roleContracts") or settings.get("readOnlySources")):
                existing = [root for root in expand_roots(roots) if os.path.isdir(root)]
                if not existing:
                    raise ValueError("Hermes project contracts need an existing workspace for preflight")
                for root in existing:
                    contracts.preflight(settings, root, workers.permitted_roles(adapter, backend))
                    report.add("OK", "worker-roles", f"{name}: Hermes project contracts: {root}; running host not checked")
            else:
                if backend == "codex":
                    workers.extra_arguments(adapter)
                report.add("OK", "worker-roles", f"{name}: Hermes {backend}: native project contracts not selected; execution not checked")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        report.add("FAIL", "worker-roles", f"{name}: {error}")
