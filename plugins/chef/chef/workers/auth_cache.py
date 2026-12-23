"""Short-TTL cache of successful auth and Codex writer-hook checks.

Failures are never stored. Cache files hold no credentials, tokens, or CLI output.
"""

import hashlib
import json
import time
from pathlib import Path

from chef.infrastructure import user_config
from chef.infrastructure.fingerprints import execution_digest
from chef.infrastructure.storage import atomic_write_json, make_private_directory
from chef.runtimes.accounts import HOME_VARIABLES

TTL_SECONDS = 30
SECRET_MARKERS = ("token", "secret", "password", "credential", "authorization", "cookie", "key")


def _directory():
    path = user_config.path().parent / "auth-cache"
    make_private_directory(path)
    return path


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _path(kind, identity):
    return _directory() / (kind + "-" + _digest(identity) + ".json")


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(value, dict) or value.get("ok") is not True:
        return None
    if time.time() > value.get("expiresAt", 0) or value.get("implementation") != execution_digest():
        return None
    blob = json.dumps(value).lower()
    if any(marker in blob for marker in SECRET_MARKERS):
        return None
    return value


def auth_identity(runtime, cwd, settings, executable):
    settings = settings or {}
    profile = settings.get("activeProfile") if isinstance(settings.get("activeProfile"), dict) else {}
    home = profile.get("profileDir") or ""
    variable = HOME_VARIABLES.get(runtime, "")
    return {"runtime": runtime, "cwd": str(Path(cwd).resolve()), "executable": executable,
            "home": home, "envHome": variable, "account": profile.get("accountKey") or profile.get("profile") or ""}


def hit_auth(runtime, cwd, settings, executable):
    saved = _read(_path("auth", auth_identity(runtime, cwd, settings, executable)))
    return saved.get("executable") if saved and saved.get("executable") == executable else None


def store_auth(runtime, cwd, settings, executable):
    atomic_write_json(_path("auth", auth_identity(runtime, cwd, settings, executable)),
                      {"ok": True, "executable": executable, "expiresAt": time.time() + TTL_SECONDS,
                       "implementation": execution_digest()}, durable=True)


def hook_identity(executable, cwd, digest):
    return {"executable": executable, "cwd": str(Path(cwd).resolve()), "digest": digest}


def hit_hooks(executable, cwd, digest):
    return _read(_path("hooks", hook_identity(executable, cwd, digest))) is not None


def store_hooks(executable, cwd, digest):
    atomic_write_json(_path("hooks", hook_identity(executable, cwd, digest)),
                      {"ok": True, "digest": digest, "expiresAt": time.time() + TTL_SECONDS,
                       "implementation": execution_digest()}, durable=True)
