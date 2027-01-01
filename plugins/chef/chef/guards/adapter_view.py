"""Expand slot tokens once, when an adapter is loaded for a bound slot.

The slot name comes from `.chef/binding.json` on the project path. There is
one adapter. Slot differences are these path substitutions, not per-slot files.
"""

import copy
import os
import re

from chef.guards.slot_binding import discover_slot_binding
from chef.infrastructure.paths import inside_real_root, same_path
from chef.infrastructure.tokens import MissingToken, expand_tokens
from chef.roles.bindings import values as slot_values

SLOT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def slot_identity(project):
    """Return `(slot directory, slot name)` when the project is that slot."""
    if not isinstance(project, str) or not project:
        return None
    folder, binding = discover_slot_binding(os.path.abspath(project))
    name = binding.get("slot") if isinstance(binding, dict) else ""
    if not isinstance(name, str) or not SLOT_NAME.fullmatch(name) or not folder:
        return None
    project = os.path.abspath(project)
    if not (same_path(project, folder) or inside_real_root(folder, project)):
        return None
    return folder, name


def _expand_list(values, tokens):
    if not isinstance(values, list):
        return values
    return [expand_tokens(item, tokens) if isinstance(item, str) else item for item in values]


def _expand_extension(extension, tokens):
    if not isinstance(extension, dict):
        return
    for key in ("entrypoint", "python"):
        if isinstance(extension.get(key), str):
            extension[key] = expand_tokens(extension[key], tokens)
    if "arguments" in extension:
        extension["arguments"] = _expand_list(extension.get("arguments"), tokens)


def _expand_provider(item, tokens):
    if not isinstance(item, dict):
        return item
    if "command" in item:
        item["command"] = _expand_list(item.get("command"), tokens)
    _expand_extension(item.get("extension"), tokens)
    return item


def _expand_paths(mapping, tokens):
    if not isinstance(mapping, dict):
        return mapping
    for roles in mapping.values():
        if not isinstance(roles, dict):
            continue
        for role, path in list(roles.items()):
            if isinstance(path, str):
                roles[role] = expand_tokens(path, tokens)
    return mapping


def _expand_authorities(authorities, tokens):
    if not isinstance(authorities, dict):
        return authorities
    expanded = {}
    for key, digest in authorities.items():
        path = expand_tokens(key, tokens) if isinstance(key, str) else key
        if path in expanded:
            raise ValueError(str(path))
        expanded[path] = digest
    return expanded


def _expand_query(query, tokens):
    if not isinstance(query, dict):
        return query
    if "command" in query:
        query["command"] = _expand_list(query.get("command"), tokens)
    _expand_extension(query.get("extension"), tokens)
    if "authorityFiles" in query:
        query["authorityFiles"] = _expand_authorities(query.get("authorityFiles"), tokens)
    return query


def _slot_fields(adapter):
    workers = adapter.get("workers") if isinstance(adapter.get("workers"), dict) else {}
    health = adapter.get("health") if isinstance(adapter.get("health"), dict) else {}
    guard = adapter.get("guard") if isinstance(adapter.get("guard"), dict) else {}
    return ((workers.get("readOnlyQueries"), "workers.readOnlyQueries"),
            (workers.get("guardCommand"), "workers.guardCommand"),
            (workers.get("roleDefinitions"), "workers.roleDefinitions"),
            (health.get("providers"), "health.providers"),
            (guard.get("missionPolicyCommand"), "guard.missionPolicyCommand"))


def unresolved_placeholder_rows(adapter, project):
    """Warn about the same unbound placeholders dispatch refuses to load."""
    if not project or not isinstance(adapter, dict) or slot_identity(project):
        return []
    rows = []
    for value, key in _slot_fields(adapter):
        for field, name in _placeholder_issues(value, key):
            rows.append(("WARN", f"{field} still contains unresolved placeholder {{{name}}}"))
    return rows


def expand_slot_fields(adapter, project):
    """Expand slot tokens in the shared command and path fields."""
    found = slot_identity(project)
    if found is None or not isinstance(adapter, dict):
        if project and isinstance(adapter, dict):
            for value, key in _slot_fields(adapter):
                _unresolved(value, key)
        return adapter
    folder, _name = found
    try:
        tokens = slot_values(adapter, folder)
        adapter = copy.deepcopy(adapter)
        health = adapter.get("health")
        if isinstance(health, dict) and isinstance(health.get("providers"), list):
            health["providers"] = [_expand_provider(item, tokens) for item in health["providers"]]
        workers = adapter.get("workers")
        if isinstance(workers, dict):
            if "guardCommand" in workers:
                workers["guardCommand"] = _expand_list(workers.get("guardCommand"), tokens)
            if "roleDefinitions" in workers:
                workers["roleDefinitions"] = _expand_paths(workers.get("roleDefinitions"), tokens)
            queries = workers.get("readOnlyQueries")
            if isinstance(queries, dict):
                for name, query in list(queries.items()):
                    queries[name] = _expand_query(query, tokens)
        guard = adapter.get("guard")
        if isinstance(guard, dict) and "missionPolicyCommand" in guard:
            guard["missionPolicyCommand"] = _expand_list(guard.get("missionPolicyCommand"), tokens)
    except MissingToken as error:
        from chef.guards.adapters import GuardOff

        raise GuardOff("정의 안 된 슬롯 변수: " + ", ".join(error.names)) from error
    except ValueError as error:
        from chef.guards.adapters import GuardOff

        raise GuardOff("슬롯 경로가 겹침: " + str(error)) from error
    return adapter


def _placeholder_issues(value, key):
    if isinstance(value, dict):
        for name, item in value.items():
            child = f"{key}.{name}" if key else str(name)
            yield from _placeholder_issues(name, child)
            yield from _placeholder_issues(item, child)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _placeholder_issues(item, f"{key}[{index}]")
    elif isinstance(value, str):
        try:
            expand_tokens(value, {})
        except MissingToken as error:
            yield key, error.names[0]


def _unresolved(value, key):
    found = next(_placeholder_issues(value, key), None)
    if found:
        from chef.guards.adapters import GuardOff
        raise GuardOff(f"{found[0]} still contains unresolved placeholder {{{found[1]}}}",
                       code="unresolved_slot")

