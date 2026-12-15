"""Read-only role identity for built-in roles. Model and effort stay in the user config."""

from dataclasses import dataclass
from pathlib import Path

from chef.infrastructure import user_config
from chef.workers import role_settings


# These native templates vary only in cache lifetime, not the scheduling role.
_CLAUDE_VARIANTS = {"dev-small-long": "dev-small", "dev-medium-long": "dev-medium",
                    "verifier-long": "verifier"}


@dataclass(frozen=True)
class Preferences:
    """Read-only input for a managed publication. Verify source bytes before committing."""

    path: Path
    source_bytes: bytes | None
    layers: tuple


def snapshot():
    """Resolve defaults without initializing or writing the user configuration."""
    path = user_config.path()
    current, raw = user_config.snapshot(path)
    resolved = role_settings.read_only_config(current)
    return Preferences(path, raw, ((str(path), resolved["workers"]),))


def logical_role(runtime, base):
    """Map an explicitly named Chef base role/template, never a project alias."""
    if runtime not in role_settings.RUNTIMES or not isinstance(base, str) or not base.startswith("chef:"):
        raise ValueError("Expected a supported runtime and a qualified Chef base role")
    name = base.removeprefix("chef:")
    if runtime == "claude":
        name = _CLAUDE_VARIANTS.get(name, name)
    if name not in role_settings.ROLES:
        raise ValueError(f"Unknown Chef base role for {runtime}: {base}")
    return name
