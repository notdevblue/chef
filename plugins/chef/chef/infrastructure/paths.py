"""infrastructure / paths."""

import contextlib
import os
import stat
import threading


def normalize(path):
    return os.path.normpath(str(path))


def inside_mission_folder(path):
    current = os.path.dirname(os.path.abspath(os.fspath(path)))
    while True:
        if os.path.isfile(os.path.join(current, "mission.md")) and os.path.isfile(
            os.path.join(current, "units.tsv")
        ):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def volume_identity(info):
    """Volume and file id for a key that a process on another Python reads back.

    On Windows, Python 3.12+ reports the 64-bit volume serial in st_dev and 3.11
    its low 32 bits, so the full value names one workspace twice.
    """
    return [info.st_dev & 0xFFFFFFFF if os.name == "nt" else info.st_dev, info.st_ino]


def same_path(first, second):
    if not first or not second:
        return False
    try:
        return os.path.samefile(first, second)
    except (OSError, ValueError):
        return canonical_path(first) == canonical_path(second)


def same_literal_path(first, second):
    """Compare fixed absolute path expressions without granting inode aliases.

    Callers use this for executable authority, where a workspace hardlink or
    symlink must not acquire the permission of its target. Traversal components
    are rejected before normalization because a link followed by ``..`` may
    have different filesystem semantics.
    """
    def expression(value):
        if not value:
            return None
        try:
            value = os.fspath(value)
            if not isinstance(value, str) or "\x00" in value or not os.path.isabs(value):
                return None
            parts = value.replace("\\", "/").split("/") if os.name == "nt" else value.split("/")
            if any(part in (".", "..") for part in parts):
                return None
            return os.path.normcase(os.path.abspath(value))
        except (TypeError, ValueError, OSError):
            return None

    left, right = expression(first), expression(second)
    return left is not None and left == right


def canonical_path(path):
    """Resolve aliases in existing parents, including for a not-yet-created path."""
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def inside_root(root, path):
    """Lexical containment; callers may deliberately distinguish link spellings."""
    root_key = os.path.normcase(os.path.abspath(root))
    path_key = os.path.normcase(os.path.abspath(path))
    try:
        return path_key != root_key and os.path.commonpath([root_key, path_key]) == root_key
    except ValueError:
        return False


def granted_read(path, grants):
    """True when the real path is a granted file or lies inside a granted directory."""
    for grant in grants:
        if same_path(path, grant) or (os.path.isdir(grant) and inside_real_root(grant, path)):
            return True
    return False


def protected_read(path, roots):
    """True when a real path is mission/slot state or repository metadata."""
    real = os.path.realpath(path)
    parts = tuple(part.casefold() for part in real.replace("\\", "/").split("/") if part)
    if ".git" in parts:
        return True
    for root in roots:
        if not root:
            continue
        resolved = os.path.realpath(root)
        if same_path(real, resolved) or inside_real_root(resolved, real):
            return True
    return False


def protected_scope(path, roots, pattern=None):
    """True when a grant-only search root overlaps mission state or .git."""
    if protected_read(path, roots):
        return True
    if isinstance(pattern, str) and ".git" in tuple(
            part.casefold() for part in pattern.replace("\\", "/").split("/") if part):
        return True
    real = os.path.realpath(path)
    if os.path.lexists(os.path.join(real, ".git")):
        return True
    return any(root and inside_real_root(real, os.path.realpath(root)) for root in roots)


def read_only_paths(value, label="workers.readOnlySources"):
    """Return resolved readOnlySources paths. A legacy {path: hash} map keeps paths only."""
    if value in (None, {}, []):
        return []
    items = list(value) if isinstance(value, dict) else value
    if not isinstance(items, list):
        raise ValueError(label + " must be an array of absolute paths")
    if len(items) > 512:
        raise ValueError(label + " is too large")
    result = []
    for name in items:
        if not isinstance(name, str) or not os.path.isabs(name) or "\x00" in name:
            raise ValueError("read-only sources need absolute file or directory paths")
        resolved = os.path.realpath(name)
        if resolved not in result:
            result.append(resolved)
    return result


def inside_real_root(root, path):
    """Containment after resolving existing aliases, including parent aliases."""
    root_key, path_key = canonical_path(root), canonical_path(path)
    if same_path(root_key, path_key):
        return False
    if inside_root(root_key, path_key):
        return True
    # Case behavior belongs to the filesystem (including case-insensitive Mac
    # volumes), not the OS name. Compare existing parents by their identity.
    parent = os.path.dirname(path_key)
    while True:
        if same_path(root_key, parent):
            return True
        next_parent = os.path.dirname(parent)
        if next_parent == parent:
            return False
        parent = next_parent


REQUEST_PATHS = threading.local()


@contextlib.contextmanager
def request_realpaths():
    nested = hasattr(REQUEST_PATHS, "memo")
    if not nested:
        REQUEST_PATHS.memo = {}
    try:
        yield
    finally:
        if not nested:
            del REQUEST_PATHS.memo


def request_realpath(path):
    memo = getattr(REQUEST_PATHS, "memo", {})
    key = os.fspath(path)
    if key not in memo:
        memo[key] = os.path.realpath(key)
    return memo[key]


def is_link(path):
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if callable(isjunction):
        return isjunction(path)
    if os.name == "nt":
        # Python 3.11 has no isjunction(), and islink() excludes junctions.
        # Inspect the node itself: following it could authorize removing the
        # real workspace behind a junction. Refuse any Windows reparse node.
        try:
            attributes = getattr(os.lstat(path), "st_file_attributes", 0)
        except (OSError, ValueError, TypeError):
            return False
        return (
            type(attributes) is int
            and attributes >= 0
            and bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
        )
    return False


def normalize_path(path):
    # This function also normalizes registry glob patterns: do not resolve them.
    # POSIX paths may name different files solely through letter case.
    value = os.path.normcase(os.path.normpath(path))
    return value.replace(os.sep, "/").rstrip("/") or "/"
