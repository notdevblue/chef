"""Project file fingerprints used by worker admission and result collection."""

import hashlib
import json
import os
import stat
from pathlib import Path

from chef.infrastructure import paths

_HASHES = {}
_CACHE_KEY = None
_DIRTY = False
_CACHE_LIMIT = 20000
_CACHE_BYTES = 4 * 1024 * 1024


def _controller():
    from chef.workers import controller
    return controller


def _cache_path():
    from chef.infrastructure import user_config
    return user_config.path().parent / "digest-cache.json"


def _ensure_cache():
    global _CACHE_KEY, _HASHES, _DIRTY
    key = str(_cache_path())
    if _CACHE_KEY == key:
        return
    if _DIRTY:
        _flush_hashes()
    _CACHE_KEY, _HASHES, _DIRTY = key, {}, False
    try:
        with open(key, "rb") as stream:
            raw = stream.read(_CACHE_BYTES + 1)
        data = json.loads(raw) if len(raw) <= _CACHE_BYTES else None
    except (OSError, ValueError, TypeError):
        return
    files = data.get("files") if isinstance(data, dict) and data.get("schema") == 1 else None
    if not isinstance(files, dict):
        return
    for name, value in files.items():
        if isinstance(name, str) and isinstance(value, list) and len(value) == 4 and isinstance(value[3], str):
            _HASHES[name] = value
            if len(_HASHES) >= _CACHE_LIMIT:
                break


def _flush_hashes():
    global _DIRTY
    if not _DIRTY:
        return
    from chef.infrastructure.storage import atomic_write_text, make_private_directory
    path = Path(_CACHE_KEY or _cache_path())
    try:
        make_private_directory(path.parent)
        atomic_write_text(path, json.dumps({"schema": 1, "files": _HASHES}, separators=(",", ":")) + "\n")
        _DIRTY = False
    except OSError:
        return


def file_digest(path, info=None):
    """SHA-256 of a regular file, reusing the digest while mtime, size and inode match."""
    global _DIRTY
    path = Path(path)
    if info is None:
        try:
            info = path.stat()
        except OSError:
            return None
    if not stat.S_ISREG(info.st_mode):
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    _ensure_cache()
    key = str(path)
    cached = _HASHES.get(key)
    stamp = [info.st_mtime_ns, info.st_size, info.st_ino]
    if isinstance(cached, list) and cached[:3] == stamp:
        return cached[3]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if len(_HASHES) >= _CACHE_LIMIT and key not in _HASHES:
        _HASHES.pop(next(iter(_HASHES)))
    _HASHES[key] = [*stamp, digest]
    _DIRTY = True
    return digest


def snapshot(project, values):
    result = {}
    for name in _controller().project_paths(project, values, "snapshot"):
        path = Path(project, name)
        result[name] = file_digest(path) if path.exists() else None
    _flush_hashes()
    return result


def _linked(entry):
    try:
        if entry.is_symlink():
            return True
        junction = getattr(entry, "is_junction", None)
        if callable(junction) and junction():
            return True
        if os.name != "nt":
            return False
        attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _identity(path, info):
    return (info.st_dev, info.st_ino) if info.st_ino else os.path.realpath(path)


def input_snapshot(project, values):
    result = {}
    for name in _controller().project_paths(project, values, "inputPaths"):
        path = Path(project, name)
        if not path.is_dir():
            result[name] = file_digest(path) if path.exists() else None
            continue
        entries, pending, seen = {}, [(path, Path(), frozenset())], 0
        try:
            while pending:
                child, relative, ancestors = pending.pop()
                seen += 1
                if seen > 250000:
                    raise ValueError("input directory exceeds 250000 entries")
                if not relative.parts and not paths.inside_real_root(project, child):
                    raise ValueError("input directory escaped the project through a link")
                info = child.stat()
                identity = _identity(child, info)
                if identity in ancestors:
                    raise ValueError("input directory contains a link cycle")
                nested = ancestors | {identity}
                with os.scandir(child) as listing:
                    for entry in listing:
                        seen += 1
                        if seen > 250000:
                            raise ValueError("input directory exceeds 250000 entries")
                        item = Path(entry.path)
                        linked = _linked(entry)
                        if linked and not paths.inside_real_root(project, item):
                            raise ValueError("input directory escaped the project through a link")
                        if entry.is_dir(follow_symlinks=linked):
                            pending.append((item, relative / entry.name, nested))
                        elif entry.is_file(follow_symlinks=linked):
                            known = None if linked else entry.stat(follow_symlinks=False)
                            entries[(relative / entry.name).as_posix()] = file_digest(item, known)
                        if len(entries) > 10000:
                            raise ValueError("input directory exceeds 10000 files")
        finally:
            _flush_hashes()
        result[name] = _controller().digest(entries)
    _flush_hashes()
    return result


def observed_snapshot(project, values):
    """Record changed path shapes without following or authorizing them.

    Admission remains file-only. A previously missing output can become a
    directory or link, including in requests saved by older installations.
    Such a path must retain its reservation until inspection, but must not
    prevent collecting the stopped worker's result.
    """
    result = {}
    for name in _controller().string_list(values, "snapshot"):
        try:
            result.update(snapshot(project, [name]))
        except ValueError as error:
            result[name] = {"kind": "invalid-path", "error": str(error)}
        except OSError as error:
            result[name] = {"kind": "unreadable", "error": type(error).__name__}
    return result


def collect_snapshots(request, result):
    after = {}
    for name in request["inputPaths"]:
        try:
            after.update(input_snapshot(request["project"], [name]))
        except (ValueError, OSError) as error:
            after[name] = {"kind": "invalid-path", "error": str(error)}
    output = {key: result[key] for key in ("ok", "errorCode", "error", "result", "runtime") if key in result}
    output.update({key: value for key, value in result.items() if key not in output})
    output.update(before=request["before"], after=after, files=observed_snapshot(request["project"], request["files"]))
    for name in request["inputPaths"]:
        path = Path(request["project"], name)
        if path.is_dir() and request.get("inputKinds", {}).get(name) != "directory":
            output["after"][name] = {"kind": "invalid-path", "error": "input became a directory after admission"}
    if any(isinstance(value, dict) for field in ("after", "files") for value in output[field].values()):
        for name in ("error", "errorCode"):
            if name in result:
                output["worker" + name[0].upper() + name[1:]] = result[name]
        output.update(ok=False, errorCode="path_snapshot_failed",
                      error="worker paths could not be snapshotted; inspect the recorded path errors")
    return output
