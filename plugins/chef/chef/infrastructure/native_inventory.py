"""Bounded native plugin discovery and semantic installation fingerprints.

Discovery is explicit. Fingerprinting and snapshot checks never invoke a CLI.
Callers mark native metadata paths so ordinary package JSON remains byte-owned.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tomllib

from chef.infrastructure import cli_process

RUNTIMES = ("claude", "codex", "grok")
HOME_VARIABLES = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME", "grok": "GROK_HOME"}
VOLATILE_FIELDS = frozenset({"lastUpdated", "installedAt", "updatedAt", "lastChecked", "lastUsed"})


class InventoryError(ValueError):
    """A discovery failure whose retry policy does not depend on its wording."""

    def __init__(self, message, *, reason, runtime, retryable=False, details=None):
        super().__init__(message)
        self.reason = reason
        self.runtime = runtime
        self.retryable = retryable
        self.details = dict(details or {})


def _canonical(path):
    return os.path.normcase(os.path.realpath(os.fspath(path)))


def _digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def fingerprint(path):
    """Identify a file's complete bytes or a directory's immediate names."""
    path = Path(path)
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError("Native fingerprints cannot follow symbolic links")
    if path.is_dir():
        return {"entries": sorted(item.name for item in path.iterdir())}
    if path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    return None


def _plugin_name(value, plugin):
    return isinstance(value, str) and value.split("@", 1)[0].casefold() == plugin.casefold()


def _stable(value):
    if isinstance(value, dict):
        return {key: _stable(item) for key, item in value.items() if key not in VOLATILE_FIELDS}
    if isinstance(value, list):
        return [_stable(item) for item in value]
    return value


def semantic_metadata(value, *, plugin="chef", marketplaces=()):
    """Select one plugin and its explicitly trusted marketplace records.

    Selected records retain nonvolatile fields: trust, enablement, version,
    source and installation location. Unrelated records cannot invalidate them.
    """
    markets = {str(item).casefold() for item in marketplaces}

    def selected_record(item):
        return isinstance(item, dict) and any(
            _plugin_name(item.get(key), plugin) for key in ("name", "id", "plugin", "pluginId"))

    def project(item):
        if selected_record(item):
            return _stable(item)
        if isinstance(item, dict):
            result = {}
            for key, child in item.items():
                if key in VOLATILE_FIELDS:
                    continue
                if _plugin_name(key, plugin) or key.casefold() in markets:
                    result[key] = _stable(child)
                else:
                    nested = project(child)
                    if nested not in (None, {}, []):
                        result[key] = nested
            return result
        if isinstance(item, list):
            return [selected for child in item if (selected := project(child)) not in (None, {}, [])]
        return item if _plugin_name(item, plugin) else None

    return project(value)


def semantic_fingerprint(path, *, plugin="chef", marketplaces=()):
    """Fingerprint explicitly selected native JSON/TOML metadata semantically."""
    path = Path(path)
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError("Native metadata cannot follow symbolic links")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError("Native metadata must be a regular file")
    raw = path.read_bytes()
    value = (tomllib.loads(raw.decode("utf-8-sig")) if path.suffix.casefold() == ".toml"
             else json.loads(raw.decode("utf-8-sig")))
    return _digest(semantic_metadata(value, plugin=plugin, marketplaces=marketplaces))


def fingerprints(paths, *, metadata_paths=(), plugin="chef", marketplaces=()):
    """Capture a reusable snapshot without native CLI or environment mutation."""
    metadata = {_canonical(path) for path in metadata_paths}
    return {str(Path(path)): (semantic_fingerprint(path, plugin=plugin, marketplaces=marketplaces)
                             if _canonical(path) in metadata else fingerprint(path))
            for path in paths}


def environment_identity(runtimes=RUNTIMES, *, env=None):
    """Observe homes and launch files without requiring every runtime to run."""
    environment = dict(os.environ if env is None else env)
    base = environment.get("USERPROFILE") if os.name == "nt" else environment.get("HOME")
    base = Path(base or Path.home())
    result = {}
    for runtime in runtimes:
        if runtime not in HOME_VARIABLES:
            raise ValueError("Unsupported native plugin runtime: " + str(runtime))
        home = environment.get(HOME_VARIABLES[runtime]) or base / ("." + runtime)
        executable = shutil.which(runtime, path=environment.get("PATH", os.defpath))
        launch = []
        if executable:
            try:
                launch_arguments = cli_process.literal_command([executable])
            except ValueError:
                # Observing an unsupported shim is safe. Selecting it for run()
                # still requires the strict literal-command execution contract.
                launch_arguments = [executable]
            for argument in launch_arguments:
                path = Path(_canonical(argument))
                launch.append({"path": _canonical(path), "sha256": fingerprint(path)})
        result[runtime] = {"home": _canonical(home), "executable": _canonical(executable) if executable else None,
                           "launchIdentity": launch}
    return result


def run(argv, *, cwd, timeout=30, env=None):
    """Run a literal CLI with owned-tree containment and a bounded deadline."""
    return cli_process.run(list(argv), "", cwd=cwd, env=dict(os.environ if env is None else env), timeout=timeout)


def native_json(runtime, cwd, *, timeout=30, env=None):
    """Read inventory once; selection and caching belong to the caller."""
    if runtime not in RUNTIMES:
        raise InventoryError("Unsupported native plugin runtime: " + str(runtime),
                             reason="native-inventory-unsupported-runtime", runtime=runtime)
    environment = dict(os.environ if env is None else env)
    try:
        executable = shutil.which(runtime, path=environment.get("PATH", os.defpath))
    except OSError as error:
        raise InventoryError("Cannot resolve " + runtime + " executable: " + str(error),
                             reason="native-inventory-process-failed", runtime=runtime, retryable=True) from error
    if not executable:
        raise InventoryError("Runtime executable is missing: " + runtime,
                             reason="native-runtime-unavailable", runtime=runtime, retryable=True)
    arguments = ["inspect", "--json"] if runtime == "grok" else ["plugin", "list", "--json"]
    try:
        completed = run([executable, *arguments], cwd=cwd, timeout=timeout, env=environment)
    except cli_process.CleanupUncertain as error:
        raise InventoryError("Cannot confirm " + runtime + " inventory process cleanup",
                             reason="native-inventory-cleanup-unconfirmed", runtime=runtime,
                             details=error.details) from error
    except subprocess.TimeoutExpired as error:
        raise InventoryError("Native " + runtime + " inventory timed out", reason="native-inventory-timeout",
                             runtime=runtime, retryable=True) from error
    except (OSError, RuntimeError) as error:
        raise InventoryError("Cannot inspect " + runtime + " plugins: " + str(error),
                             reason="native-inventory-process-failed", runtime=runtime, retryable=True) from error
    except ValueError as error:
        raise InventoryError(str(error), reason="native-inventory-unsupported-launch", runtime=runtime) from error
    if completed.returncode:
        raise InventoryError("Cannot inspect " + runtime + " plugins: " + completed.stderr.strip(),
                             reason="native-inventory-process-failed", runtime=runtime, retryable=True)
    try:
        value = json.loads(completed.stdout)
    except ValueError as error:
        raise InventoryError("Invalid " + runtime + " plugin inventory", reason="native-inventory-invalid-json",
                             runtime=runtime) from error
    expected = list if runtime == "claude" else dict
    if not isinstance(value, expected):
        raise InventoryError("Invalid " + runtime + " plugin inventory shape",
                             reason="native-inventory-invalid-shape", runtime=runtime)
    return value


def codex_home(environment=None):
    """Return the Codex configuration root as a string.

    A non-empty ``CODEX_HOME`` wins. Otherwise the path is the user home plus
    ``.codex``, the same root Codex registration and doctor already share.
    """
    env = os.environ if environment is None else environment
    selected = env.get("CODEX_HOME")
    if isinstance(selected, str) and selected:
        return selected
    return os.path.join(os.path.expanduser("~"), ".codex")


def version_key(text):
    return tuple(int(part) if part.isdigit() else 0 for part in str(text).split("."))


def version_relation(left, right):
    """Classify two version texts. Empty or missing values are not a match."""
    if not left or not right:
        return "unknown"
    return "match" if left == right else "differ"


def _read_json(path):
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def repo_versions():
    from chef.locations import PLUGIN_ROOT

    plugin = str(PLUGIN_ROOT)
    versions = {}
    for key, path, pick in (
        ("claude", os.path.join(plugin, ".claude-plugin", "plugin.json"), lambda item: item.get("version")),
        ("codex", os.path.join(plugin, ".codex-plugin", "plugin.json"), lambda item: item.get("version")),
        (
            "marketplace",
            os.path.join(plugin, "..", "..", ".claude-plugin", "marketplace.json"),
            lambda item: next((entry.get("version") for entry in item.get("plugins", []) if entry.get("name") == "chef"), None),
        ),
    ):
        try:
            versions[key] = pick(_read_json(path))
        except (OSError, ValueError):
            versions[key] = None
    return versions


def installed_versions():
    home = os.path.expanduser("~")
    claude = None
    try:
        info = _read_json(os.path.join(home, ".claude", "plugins", "installed_plugins.json"))
        entries = (info.get("plugins") or {}).get("chef@chef")
        entry = entries[0] if isinstance(entries, list) and entries else entries
        claude = (entry or {}).get("version")
    except (OSError, ValueError, AttributeError):
        pass
    cache = os.path.join(codex_home(), "plugins", "cache", "chef-codex", "chef")
    codex = sorted(os.listdir(cache), key=version_key) if os.path.isdir(cache) else []
    return claude, codex


def check_versions(report, runtime=None):
    repo = repo_versions()
    claude, codex = installed_versions()
    if version_relation(repo["marketplace"], repo["claude"]) == "differ":
        report.add(
            "FAIL", "version", f"plugin.json {repo['claude']} ≠ marketplace.json {repo['marketplace']}"
        )
    if repo["claude"] and runtime in (None, "claude"):
        level = "OK" if version_relation(claude, repo["claude"]) == "match" else "WARN"
        report.add(level, "version", f"Claude chef 저장소 {repo['claude']} / 설치 {claude or '없음'}")
    if repo["codex"] and runtime in (None, "codex"):
        latest = codex[-1] if codex else None
        level = "OK" if version_relation(latest, repo["codex"]) == "match" else "WARN"
        report.add(
            level, "version", f"Codex chef 저장소 {repo['codex']} / 설치 캐시 {', '.join(codex) or '없음'}"
        )
