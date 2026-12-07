"""Chef model projection for built-in roles and project-provided native definitions."""

import json
import re
import tomllib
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
    version = current.get("configVersion")
    if version is not None and (type(version) is not int or version != user_config.CONFIG_VERSION):
        raise ValueError(f"Unsupported Chef configVersion: {version!r}")
    role_settings.validate_config(current, complete=version is not None)
    resolved = current if version is not None else role_settings.initialize(current)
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


def project(runtime, logical, definition, *, prepared, stage="initial"):
    """Apply Chef policy to a fully decorated native definition without changing its instructions."""
    return render(runtime, definition, role_settings.resolve(runtime, logical, prepared=prepared, stage=stage))


def render(runtime, source, config):
    """Keep role instructions intact; native headers are generated from model settings."""
    if runtime == "codex":
        parsed = tomllib.loads(source)
        if all((parsed.get(field) or "inherit") == config[key]
               for field, key in (("model", "model"), ("model_reasoning_effort", "effort"))):
            return source
        assignment = re.search(r"(?m)^developer_instructions[ \t]*=", source)
        if not assignment:
            raise ValueError("Codex role has no developer_instructions")
        header, body = source[:assignment.start()], source[assignment.start():]
        for field, key in (("model", "model"), ("model_reasoning_effort", "effort")):
            header = re.sub(r"(?m)^" + field + r"[ \t]*=.*\n?", "", header)
            if config[key] != "inherit":
                header = header.rstrip() + "\n" + field + " = " + json.dumps(config[key]) + "\n"
        return header.rstrip() + "\n\n" + body
    opening, header, body = source.split("---", 2)
    if opening.strip():
        raise ValueError("role has invalid frontmatter")
    for key in ("model", "effort"):
        header, count = re.subn(r"(?m)^" + key + r":[^\n]*", lambda _: key + ": " + config[key], header)
        if not count:
            header = header.rstrip() + "\n" + key + ": " + config[key] + "\n"
    return "---" + header + "---" + body
