"""Identify the complete implementation, including extracted dependencies."""

import hashlib
import json
import tempfile
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT = {}


def implementation_digest(root=None, *, excludes=()):
    if root is None:
        cached = _DEFAULT.get(excludes)
        if cached is not None:
            return cached
        value = _cached_digest(PACKAGE_ROOT, excludes)
        _DEFAULT[excludes] = value
        return value
    return _digest(Path(root), excludes)


def _stamp(root, excludes):
    rows = []
    for path in sorted(root.rglob("*.py")):
        if any(path.is_relative_to(root / name) for name in excludes):
            continue
        info = path.stat()
        rows.append((path.relative_to(root).as_posix(), info.st_mtime_ns, info.st_size))
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("utf-8")).hexdigest()


def _stamp_path(root, excludes):
    key = hashlib.sha256(f"{root.resolve()}|{','.join(excludes)}".encode("utf-8")).hexdigest()
    return Path(tempfile.gettempdir()) / f"chef-digest-{key}"


def _cached_digest(root, excludes):
    stamp = _stamp(root, excludes)
    path = _stamp_path(root, excludes)
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("stamp") == stamp and isinstance(saved.get("digest"), str):
            return saved["digest"]
    except (OSError, ValueError, TypeError):
        pass
    digest = _digest(root, excludes)
    try:
        path.write_text(json.dumps({"stamp": stamp, "digest": digest}), encoding="utf-8")
    except OSError:
        pass
    return digest


def _digest(root, excludes):
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        if any(path.is_relative_to(root / name) for name in excludes):
            continue
        relative = path.relative_to(root).as_posix().encode("utf-8")
        content = path.read_bytes()
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def execution_digest(root=None):
    """Presentation-only dashboard updates do not revoke running role work."""
    return implementation_digest(root, excludes=("dashboard",))
