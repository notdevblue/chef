"""Project file fingerprints used by worker admission and result collection."""

import hashlib
import os
import stat
from pathlib import Path

from chef.infrastructure import paths

_HASHES = {}


def _controller():
    from chef.workers import controller
    return controller


def file_digest(path):
    """SHA-256 of a regular file, reusing the digest while mtime, size and inode match."""
    path = Path(path)
    try:
        info = path.stat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    key = (str(path), info.st_mtime_ns, info.st_size, info.st_ino)
    cached = _HASHES.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if len(_HASHES) > 4096:
        _HASHES.clear()
    _HASHES[key] = digest
    return digest


def snapshot(project, values):
    result = {}
    for name in _controller().project_paths(project, values, "snapshot"):
        path = Path(project, name)
        result[name] = file_digest(path) if path.exists() else None
    return result


def input_snapshot(project, values):
    result = {}
    for name in _controller().project_paths(project, values, "inputPaths"):
        path = Path(project, name)
        if not path.is_dir():
            result[name] = file_digest(path) if path.exists() else None
            continue
        entries = {}
        pending, seen = [(path, Path(), frozenset())], 0
        while pending:
            child, relative, ancestors = pending.pop()
            seen += 1
            if seen > 250000:
                raise ValueError("input directory exceeds 250000 entries")
            if not paths.inside_real_root(project, child):
                raise ValueError("input directory escaped the project through a link")
            if child.is_dir():
                info = child.stat()
                identity = (info.st_dev, info.st_ino) if info.st_ino else os.path.realpath(child)
                if identity in ancestors:
                    raise ValueError("input directory contains a link cycle")
                pending.extend((item, relative / item.name, ancestors | {identity}) for item in child.iterdir())
            elif child.is_file():
                entries[relative.as_posix()] = file_digest(child)
            if len(entries) > 10000:
                raise ValueError("input directory exceeds 10000 files")
        result[name] = _controller().digest(entries)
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
