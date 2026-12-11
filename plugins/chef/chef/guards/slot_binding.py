"""Persist the adapter registry chosen at slot start so later processes can reuse it.

Slot create/start and Hermes chef_slot often run with different environments
(HAN_ADAPTERS_DIR vs $HERMES_HOME/chef/adapters). The binding file is the
slot's own record of the registry path and a stable project identity, so
those environments cannot silently diverge.
"""

from __future__ import annotations

import json
import contextlib
import glob
import os
import re

from chef.infrastructure.paths import canonical_path, normalize_path, same_path
from chef.infrastructure.storage import atomic_write_text
from chef.infrastructure.locking import FileLock

BINDING_RELATIVE = (".chef", "binding.json")
BINDING_SCHEMA = 1
PATH_KINDS = ("path", "canonicalPath", "p4ClientRoot")


def binding_path(slot):
    return os.path.join(slot, *BINDING_RELATIVE)


def read_p4_client(slot):
    try:
        with open(os.path.join(slot, ".p4config"), encoding="utf-8-sig") as handle:
            match = re.search(r"^P4CLIENT=(.*)$", handle.read(), re.M)
    except OSError:
        return ""
    return match.group(1).strip() if match else ""


def project_identities(path, *, p4_client="", p4_root="", project_id=""):
    """Stable ids for a project/slot folder: live paths plus optional Perforce identity."""
    identities = []
    seen = set()

    def add(kind, value):
        if not value:
            return
        key = (kind, value)
        if key in seen:
            return
        seen.add(key)
        identities.append({"kind": kind, "value": value})

    if path:
        absolute = os.path.abspath(path)
        add("path", absolute)
        add("canonicalPath", canonical_path(absolute))
    client = p4_client or (read_p4_client(path) if path else "")
    add("p4Client", client)
    root = p4_root or (path if client else "")
    if root:
        add("p4ClientRoot", os.path.abspath(root))
        add("p4ClientRoot", canonical_path(root))
    add("projectId", project_id)
    return identities


def identities_match(folder, recorded):
    if not folder or not recorded:
        return False
    live = project_identities(folder)
    live_paths = [item["value"] for item in live if item["kind"] in PATH_KINDS]
    recorded_paths = [
        item.get("value") for item in recorded if isinstance(item, dict) and item.get("kind") in PATH_KINDS
    ]
    for left in live_paths:
        for right in recorded_paths:
            if right and (same_path(left, right) or left == right or canonical_path(left) == canonical_path(right)):
                return True
    live_clients = {item["value"] for item in live if item["kind"] == "p4Client" and item["value"]}
    recorded_clients = {
        item.get("value")
        for item in recorded
        if isinstance(item, dict) and item.get("kind") == "p4Client" and item.get("value")
    }
    return bool(live_clients and live_clients & recorded_clients)


def read_slot_binding(slot):
    path = binding_path(slot)
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("schema") != BINDING_SCHEMA:
        return {}
    registry = data.get("registry")
    if not isinstance(registry, str) or not registry:
        return {}
    return data


def discover_slot_binding(start):
    folder = os.path.abspath(start)
    while True:
        binding = read_slot_binding(folder)
        if binding:
            return folder, binding
        parent = os.path.dirname(folder)
        if parent == folder:
            return "", {}
        folder = parent


def write_slot_binding(slot, payload):
    body = dict(payload)
    body["schema"] = BINDING_SCHEMA
    path = binding_path(slot)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write_text(path, json.dumps(body, ensure_ascii=False, indent=2) + "\n")
    return path


def root_rank(root):
    """Exact roots outrank globs. Globs rank by how many segments contain no pattern."""
    parts = [part for part in normalize_path(root).split("/") if part]
    literal = sum(not glob.has_magic(part) for part in parts)
    return (int(not any(glob.has_magic(part) for part in parts)), literal)


def match_rank(folder, entry, *, slot_name="", allow_basename=False):
    from chef.guards.adapters import root_matches

    ranks = [root_rank(root) for root in entry.get("roots") or []
             if isinstance(root, str) and root_matches(folder, root)]
    if ranks:
        return max(ranks)
    if identities_match(folder, entry.get("identities") or []):
        return (-1, 0)
    if allow_basename and slot_name:
        for root in entry.get("roots") or []:
            if isinstance(root, str) and os.path.basename(root.rstrip("/\\")) == slot_name:
                return (-2, 0)
    return None


def entry_matches(folder, entry, *, slot_name="", allow_basename=False):
    return match_rank(folder, entry, slot_name=slot_name, allow_basename=allow_basename) is not None


class AdapterTie(ValueError):
    """Several registry entries match one folder at the same specificity."""

    def __init__(self, names):
        self.names = tuple(names)
        super().__init__(", ".join(str(name) for name in self.names))


def select_entry(entries, folder, *, slot_name="", allow_basename=False):
    """Pick the most specific registry entry. Equal specificity is an error."""
    ranked = []
    for entry in entries:
        rank = match_rank(folder, entry, slot_name=slot_name, allow_basename=allow_basename)
        if rank is not None:
            ranked.append((rank, entry))
    if not ranked:
        return None
    best = max(rank for rank, _entry in ranked)
    winners = [entry for rank, entry in ranked if rank == best]
    names = list(dict.fromkeys(entry.get("adapter") for entry in winners))
    if len(names) != 1:
        raise AdapterTie(names)
    return winners[0]


def associate_entry(entries, slot, name):
    return select_entry(entries, slot, slot_name=name, allow_basename=True)


def selection_warnings(entries):
    from chef.guards.adapters import root_matches

    notes, seen, folders = [], set(), []
    for entry in entries:
        for root in entry.get("roots") or []:
            if not isinstance(root, str):
                continue
            text = root.replace("\\", "/")
            if glob.has_magic(root):
                star = min((text.find(mark) for mark in "*?[" if mark in text), default=-1)
                slash = text.rfind("/", 0, star) if star >= 0 else -1
                parent = text[:slash] if slash >= 0 and "/" not in text[slash + 1:] else ""
                if parent and os.path.isdir(parent):
                    with contextlib.suppress(OSError):
                        folders.extend(
                            os.path.join(parent, name) for name in os.listdir(parent)
                            if os.path.isdir(os.path.join(parent, name))
                        )
            elif os.path.isdir(root):
                folders.append(root)
    for folder in folders:
        key = os.path.normcase(os.path.abspath(folder))
        if key in seen:
            continue
        seen.add(key)
        try:
            select_entry(entries, folder)
        except AdapterTie as error:
            notes.append(("tie", error.names)) if ("tie", error.names) not in notes else None
    copies = []
    for entry in entries:
        roots = [root for root in entry.get("roots") or [] if isinstance(root, str) and not glob.has_magic(root)]
        if len(roots) != 1:
            continue
        base = os.path.basename(roots[0].rstrip("/\\"))
        name = str(entry.get("adapter") or "")
        if not base or not name.endswith("-" + base):
            continue
        if any(isinstance(root, str) and glob.has_magic(root) and root_matches(roots[0], root)
               for other in entries if other is not entry for root in other.get("roots") or []):
            copies.append(name)
    distinct = tuple(dict.fromkeys(copies))
    if len(distinct) >= 2:
        notes.append(("copies", distinct))
    return notes


def merge_entry_identities(entry, identities):
    existing = [item for item in (entry.get("identities") or []) if isinstance(item, dict)]
    seen = {(item.get("kind"), item.get("value")) for item in existing}
    merged = list(existing)
    for item in identities:
        key = (item.get("kind"), item.get("value"))
        if key in seen or not item.get("kind") or not item.get("value"):
            continue
        seen.add(key)
        merged.append(item)
    entry["identities"] = merged
    return entry


def plan_slot_registry(config, name, *, entries=None, identities=None):
    """Return binding/registry bytes without publishing either side."""
    from chef.guards import adapters

    slot = config.slot_path(name)
    runtime = getattr(config, "runtime", "claude")
    registry = adapters.resolve_registry(runtime, project=slot)
    identities = identities if identities is not None else project_identities(
        slot,
        p4_client=config.client_of(name) if getattr(getattr(config, "vcs", None), "has_workspaces", False) else read_p4_client(slot),
        p4_root=slot,
        project_id=getattr(config, "project_name", ""),
    )
    payload = {
        "registry": registry.path,
        "registrySource": registry.source,
        "runtime": runtime,
        "slot": name,
        "project": os.path.abspath(getattr(config, "main", "") or os.path.dirname(os.path.dirname(slot))),
        "identities": identities,
        "adapter": "",
        "adapterPath": "",
    }
    outputs = {}
    if registry.path and (entries is not None or os.path.isdir(registry.path)):
        registry_file = os.path.join(registry.path, adapters.REGISTRY_FILE)
        try:
            entries = (json.loads(json.dumps(entries)) if entries is not None else
                       adapters.load_registry(registry.path) if os.path.isfile(registry_file) else [])
        except adapters.GuardOff:
            entries = []
        entry = associate_entry(entries, slot, name)
        if entry is not None:
            merge_entry_identities(entry, identities)
            validate_registry_claim(entry, entries)
            payload["adapter"] = entry["adapter"]
            payload["adapterPath"] = os.path.join(registry.path, entry["adapter"], "adapter.json")
            outputs[registry_file] = (json.dumps(entries, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if not payload["registry"]:
        # In-tree adapter projects have no registry to persist. chef_slot then
        # uses the planted adapter or fails loudly with the paths it tried.
        return {}
    outputs[binding_path(slot)] = (json.dumps({**payload, "schema": BINDING_SCHEMA}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return outputs


def record_slot_registry(config, name):
    """Write the starter-resolved registry into the slot and refresh identity fields."""
    from chef.guards import adapters

    registry = adapters.resolve_registry(getattr(config, "runtime", "claude"), project=config.slot_path(name))
    if not registry.path:
        return ""
    # Planning must read the latest shared file under the same short boundary
    # as every extension writer. Never restore its whole bytes from a slot journal.
    # A missing registry is only a binding hint. Do not create its directory
    # merely to record that hint; there is no shared metadata to mutate yet.
    registry_exists = os.path.isdir(registry.path)
    with registry_lock(registry.path) if registry_exists else contextlib.nullcontext():
        outputs = plan_slot_registry(config, name)
        for path, data in outputs.items():
            if not registry_exists and path != binding_path(config.slot_path(name)):
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            atomic_write_text(path, data.decode("utf-8"))
    return binding_path(config.slot_path(name)) if outputs else ""


def registry_lock(registry_path, timeout=5):
    """Canonical, short metadata boundary used by Chef and its extensions."""
    return FileLock(os.path.join(registry_path, ".chef-registry.lock"), "adapter registry", timeout=timeout)


def _registry_entry(entries, name):
    matches = [item for item in entries if item.get("adapter") == name]
    if len(matches) > 1:
        raise ValueError("adapter registry contains duplicate entry identity")
    return matches[0] if matches else None


def read_registry_entry(registry_path, adapter_name):
    """Observe an atomically published entry without creating maintenance files.

    The value is a snapshot, not a lease. Writers must pass it as ``expected``
    to update_registry_entry, which rechecks it under the metadata lock.
    """
    from chef.guards import adapters

    return _registry_entry(adapters.load_registry(registry_path), adapter_name)


def _exclusive_paths(entry):
    values = list(entry.get("roots") or [])
    for item in entry.get("identities") or []:
        if isinstance(item, dict) and item.get("kind") in PATH_KINDS:
            values.append(item.get("value"))
    return [value for value in values if isinstance(value, str) and value and not glob.has_magic(value)]


def _exclusive_clients(entry):
    return {item["value"] for item in entry.get("identities") or []
            if isinstance(item, dict) and item.get("kind") == "p4Client"
            and isinstance(item.get("value"), str) and item["value"]}


def validate_registry_claim(entry, entries):
    """Reject another adapter's exact workspace claims, preserving broad fallbacks.

    Project IDs describe groups and may be shared. Literal roots and path/client
    identities identify a workspace, including aliases of the same directory.
    """
    from chef.guards.adapters import root_matches

    paths, clients = _exclusive_paths(entry), _exclusive_clients(entry)
    for other in entries:
        if other.get("adapter") == entry["adapter"]:
            continue
        if any(root_matches(first, second) for first in paths for second in _exclusive_paths(other)):
            raise ValueError("adapter registry exclusive root belongs to another adapter: " + other["adapter"])
        if clients.intersection(_exclusive_clients(other)):
            raise ValueError("adapter registry exclusive client belongs to another adapter: " + other["adapter"])


def update_registry_entry(registry_path, entry, *, expected):
    """CAS one entry while preserving unrelated entries, including on retry.

    ``expected=None`` means the identity must not exist. A previously published
    desired entry is an idempotent success even after an interrupted caller.
    Recovery callers persist only this entry intent, never the whole registry.
    """
    from chef.guards import adapters

    if (not isinstance(entry, dict) or not isinstance(entry.get("adapter"), str)
            or not adapters.valid_mission_id(entry["adapter"]) or not isinstance(entry.get("roots"), list)
            or any(not isinstance(root, str) for root in entry["roots"])):
        raise ValueError("registry entry requires a valid adapter identity and roots")
    if expected is not None and (not isinstance(expected, dict) or expected.get("adapter") != entry["adapter"]):
        raise ValueError("registry expected entry identity differs")
    # Round-tripping also rejects non-JSON values before taking the lock.
    entry = json.loads(json.dumps(entry, allow_nan=False))
    with registry_lock(registry_path):
        entries = adapters.load_registry(registry_path)
        current = _registry_entry(entries, entry["adapter"])
        if current != entry and current != expected:
            raise ValueError("adapter registry entry changed during publication")
        # Own-entry CAS cannot detect another writer claiming this workspace.
        # Revalidate against the latest complete registry inside the same lock.
        validate_registry_claim(entry, entries)
        if current == entry:
            return {"changed": False, "entry": current}
        if current is None:
            entries.append(entry)
        else:
            entries[entries.index(current)] = entry
        path = os.path.join(registry_path, adapters.REGISTRY_FILE)
        atomic_write_text(path, json.dumps(entries, ensure_ascii=False, indent=2) + "\n", durable=True)
        return {"changed": True, "entry": entry}
