"""One user-wide Chef configuration, shared by all runtime installations."""

import json
from pathlib import Path

from chef.infrastructure.locking import FileLock
from chef.infrastructure.storage import atomic_write_text, make_private_directory

MAX_BYTES = 1024 * 1024
CONFIG_VERSION = 2
LEGACY_VERSION = 1


def path():
    return Path.home() / ".chef" / "config.json"


def snapshot(source):
    try:
        with source.open("rb") as stream:
            payload = stream.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return {}, None
    if len(payload) > MAX_BYTES:
        raise ValueError(f"Chef global configuration exceeds 1 MiB: {source}")
    try:
        value = json.loads(payload)
    except ValueError as error:
        raise ValueError(f"Invalid Chef global configuration: {source}") from error
    if not isinstance(value, dict):
        raise ValueError(f"Chef global configuration must be an object: {source}")
    return value, payload


def read():
    return snapshot(path())[0]


def version_of(value):
    version = value.get("configVersion")
    if "configVersion" in value and (type(version) is not int or version not in (LEGACY_VERSION, CONFIG_VERSION)):
        raise ValueError(f"Unsupported Chef configVersion: {version!r}; check {path()} and the installed Chef version")
    return version


def format_config(value):
    """Keep short role/runtime entries together without compacting other settings."""
    def render(item, keys):
        level = len(keys)
        indent = "  " * level
        in_roles = keys[:2] == ("workers", "roles")
        if in_roles and level in (4, 6) and isinstance(item, dict) and item.keys() <= {"model", "effort"}:
            return json.dumps(item, ensure_ascii=False)
        if isinstance(item, dict) and item and (not keys or keys == ("workers",) or in_roles):
            rows = (indent + "  " + json.dumps(key, ensure_ascii=False) + ": " + render(child, (*keys, key))
                    for key, child in item.items())
            return "{\n" + ",\n".join(rows) + "\n" + indent + "}"
        return json.dumps(item, ensure_ascii=False, indent=2).replace("\n", "\n" + indent)

    return render(value, ()) + "\n"


def ensure(initialize, validate, *, repair=False):
    """Publish initialization once; never replace existing choices or invalid data."""
    source = path()

    def ready(value):
        version = version_of(value)
        validate(value, complete=False)
        if version is not None:
            try:
                validate(value, complete=True)
                return version == CONFIG_VERSION
            except ValueError:
                if not repair:
                    raise
        return False

    value, _ = snapshot(source)
    if ready(value):
        return {"status": "ready", "path": str(source), "config": value}
    make_private_directory(source.parent)
    with FileLock(source.with_suffix(".lock"), "Chef global config", timeout=10):
        value, before = snapshot(source)
        if ready(value):
            return {"status": "ready", "path": str(source), "config": value}
        if source.is_symlink():
            raise ValueError(f"Inspect the linked global configuration before initializing it: {source}")
        initialized = initialize(value)
        initialized["configVersion"] = CONFIG_VERSION
        validate(initialized, complete=True)
        payload = format_config(initialized)
        if len(payload.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Initialized Chef global configuration exceeds 1 MiB")
        if snapshot(source)[1] != before:
            raise ValueError("Chef global configuration changed during initialization; retry")
        atomic_write_text(source, payload, durable=True)
        status = "created" if before is None else "completed"
        if version_of(value) == LEGACY_VERSION:
            status = "migrated"
        return {"status": status, "path": str(source), "config": initialized}
