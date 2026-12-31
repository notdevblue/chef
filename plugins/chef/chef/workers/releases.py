"""Compare the dispatching Chef tree with another runtime's installed plugin.

Install roots come from the host inventory already used for onboarding.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

from chef.infrastructure.fingerprints import execution_digest
from chef.locations import PLUGIN_ROOT

REJECTION_NAME = "startup-rejection.json"
_MANIFESTS = (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".grok-plugin/plugin.json")
_INSTALLS = {}


class InstallMismatch(ValueError):
    """The target runtime is not running this Chef release."""

    def __init__(self, owner_runtime, owner_version, worker_runtime, worker_version):
        self.owner_runtime = owner_runtime
        self.owner_version = owner_version
        self.worker_runtime = worker_runtime
        self.worker_version = worker_version
        text = (
            f"{owner_runtime} chef {owner_version} cannot start a {worker_runtime} worker "
            f"on chef {worker_version}. Update the {worker_runtime} plugin."
        )
        if owner_version == worker_version:
            text += " The installed Chef files do not match."
        super().__init__(text)


def manifest_version(root=None):
    root = PLUGIN_ROOT if root is None else Path(root)
    for relative in _MANIFESTS:
        path = root / relative
        if not path.is_file():
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig")).get("version")
        except (OSError, ValueError):
            continue
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def record_rejection(directory, value):
    from chef.infrastructure.storage import atomic_write_json

    owner = value.get("owner") if isinstance(value.get("owner"), dict) else {}
    release = value.get("release")
    atomic_write_json(Path(directory) / REJECTION_NAME, {
        "code": "install_mismatch",
        "writerRuntime": owner.get("runtime") if isinstance(owner.get("runtime"), str) else "",
        "readerRuntime": value.get("backend") if isinstance(value.get("backend"), str) else "",
        "writerVersion": release if isinstance(release, str) else "",
        "readerVersion": manifest_version(),
    })


def rejection_error(payload):
    if not isinstance(payload, dict) or payload.get("code") != "install_mismatch":
        return None
    writer_runtime = payload.get("writerRuntime")
    reader_runtime = payload.get("readerRuntime")
    writer_version = payload.get("writerVersion")
    reader_version = payload.get("readerVersion")
    return InstallMismatch(
        writer_runtime if isinstance(writer_runtime, str) and writer_runtime else "coordinator",
        writer_version if isinstance(writer_version, str) and writer_version else "unknown",
        reader_runtime if isinstance(reader_runtime, str) and reader_runtime else "worker",
        reader_version if isinstance(reader_version, str) and reader_version else "unknown",
    )


def read_rejection(directory):
    path = Path(directory) / REJECTION_NAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rejection_error(payload)


def _enabled_root(runtime, cwd, env):
    from chef.cli import onboard
    from chef.cli.grok_doctor import resolve_grok_install
    from chef.infrastructure import native_inventory

    executable = shutil.which(runtime, path=env.get("PATH"))
    if not executable:
        raise ValueError(f"Install {runtime} and add it to PATH before dispatching a {runtime} worker")
    if runtime == "grok":
        inspection = native_inventory.native_json("grok", cwd, env=env)
        listed = onboard.read_host_json(executable, ["plugin", "list", "--json"], cwd, env)
        found = resolve_grok_install(listed if isinstance(listed, list) else [], inspection)
        if found["problem"] or not found["root"]:
            raise ValueError(_bind_failure(runtime, env, "enabled install was not found"))
        return found["root"]
    if runtime == "claude":
        inventory = native_inventory.native_json("claude", cwd, env=env)
        package = onboard.installed(inventory, "id", "chef@chef")
        if not package.get("enabled"):
            raise ValueError(_bind_failure(runtime, env, "Chef plugin is not enabled"))
        return package["installPath"]
    if runtime == "codex":
        inventory = onboard.read_host_json(
            executable, ["plugin", "list", "--marketplace", "chef-codex", "--json"], cwd, env)
        installed = inventory.get("installed") if isinstance(inventory, dict) else None
        package = onboard.installed(installed or [], "pluginId", "chef@chef-codex")
        if not package.get("enabled") or not isinstance(package.get("version"), str) or not package["version"]:
            raise ValueError(_bind_failure(runtime, env, "Chef plugin is not enabled"))
        home = env.get("CODEX_HOME") or Path(env.get("HOME") or Path.home()) / ".codex"
        return Path(home) / "plugins/cache/chef-codex/chef" / package["version"]
    raise ValueError("unsupported worker runtime")


def install_of(runtime, cwd, env):
    """Return the enabled Chef root and manifest version for one runtime."""
    from chef.infrastructure.native_inventory import HOME_VARIABLES

    key = (runtime, os.path.realpath(cwd), execution_digest(),
           tuple((name, env.get(variable)) for name, variable in HOME_VARIABLES.items()))
    if key not in _INSTALLS:
        root = Path(_enabled_root(runtime, cwd, env)).resolve()
        _INSTALLS[key] = {"root": str(root), "version": manifest_version(root)}
    return dict(_INSTALLS[key])


def _bind_failure(runtime, env, detail):
    from chef.infrastructure.native_inventory import HOME_VARIABLES

    homes = ", ".join(f"{variable}={env.get(variable) or 'unset'}" for variable in HOME_VARIABLES.values())
    return f"Chef install bind failed for {runtime}: {detail}; homes: {homes}"


def require_compatible(owner_runtime, worker_runtime, cwd, env):
    """Refuse a cross-runtime worker when that runtime's Chef is a different release."""
    root = PLUGIN_ROOT
    if isinstance(owner_runtime, str) and owner_runtime and owner_runtime != worker_runtime:
        target = install_of(worker_runtime, cwd, env)
        source_version = manifest_version() or "unknown"
        target_version = target.get("version") or "unknown"
        if (execution_digest(PLUGIN_ROOT / "chef") != execution_digest(Path(target["root"]) / "chef")
                or source_version != target_version):
            raise InstallMismatch(owner_runtime, source_version, worker_runtime, target_version)
        root = Path(target["root"])
    if not (Path(root) / "chef" / "workers" / "identity.py").is_file():
        raise ValueError(f"Chef install at {root} is missing chef.workers.identity")


def note_install_skew(report, cwd=None, env=None):
    """Flag enabled Chef installs whose versions disagree."""
    cwd = os.getcwd() if cwd is None else cwd
    env = dict(os.environ if env is None else env)
    found = {}
    for runtime in ("claude", "codex", "grok"):
        try:
            version = install_of(runtime, cwd, env).get("version") or ""
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            continue
        if version:
            found[runtime] = version
    if len(set(found.values())) < 2:
        return
    report.add(
        "WARN", "install-versions",
        "enabled Chef installs differ: " + ", ".join(f"{runtime} {version}" for runtime, version in found.items()),
    )
