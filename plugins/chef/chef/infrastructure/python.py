"""Carry the running Python into child CLI hooks without a system-wide alias."""

import hashlib
import os
import shlex
import stat
import sys
import tempfile
from pathlib import Path

from chef.infrastructure.paths import same_literal_path

# IO_REPARSE_TAG_APPEXECLINK. Windows app execution aliases are not readable files.
APPEXEC_LINK = 0x8000001B


def stable_interpreter_text(text):
    """Replace this process's interpreter path spellings so fingerprints ignore argv0."""
    names = {sys.executable, os.path.abspath(sys.executable)}
    for resolve in (executable_path, running_executable):
        try:
            names.add(str(resolve(sys.executable) if resolve is executable_path else resolve()))
        except (OSError, ValueError):
            pass
    for path in sorted((item for item in names if item), key=len, reverse=True):
        text = text.replace(path, "{python}").replace(path.replace("\\", "/"), "{python}")
    name = Path(sys.executable).name
    return text.replace('"' + name + '"', '"{python}"').replace("'" + name + "'", "'{python}'")


def running_executable():
    """Return this process image without launching or trusting another alias."""
    if os.name != "nt":
        return Path(sys.executable).resolve(strict=True)
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    length = kernel.GetModuleFileNameW(None, buffer, len(buffer))
    if not length or length >= len(buffer):
        raise OSError("cannot identify the running Python image")
    return Path(buffer.value).resolve(strict=True)


def same_running_image(selected):
    """True when `selected` names this process, before any other alias is trusted."""
    if same_literal_path(selected, sys.executable):
        return True
    return same_literal_path(selected, running_executable())


def digest_file(path):
    """Hash one absolute regular file. Symlinks are not authority."""
    path = Path(path)
    if not path.is_absolute() or not path.is_file() or path.is_symlink():
        raise ValueError("query authority must be an absolute regular file")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def executable_path(value):
    """Resolve an executable, including this process's Windows app alias."""
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("query provider executable must be an absolute path")
    try:
        path = path.resolve(strict=True)
        digest_file(path)
        return path
    except OSError:
        # App execution aliases cannot be read as files. Only the alias of this
        # already-running Python can be resolved without launching it.
        if os.name != "nt" or not same_literal_path(value, sys.executable):
            raise
        actual = running_executable()
        digest_file(actual)
        return actual


# The guard that revalidates a binding may run another Python than the
# dispatcher. On Windows st_dev differs by version (Python 3.12 reports the
# 64-bit volume serial, 3.11 the 32-bit one) for the same file, so it is not
# part of the alias identity. Bindings stored with a device still compare.
ALIAS_FIELDS = ("inode", "mtimeNs", "size", "tag")


def alias_identity(path):
    metadata = Path(path).lstat()
    return {"inode": metadata.st_ino, "mtimeNs": metadata.st_mtime_ns,
            "size": metadata.st_size, "tag": getattr(metadata, "st_reparse_tag", 0)}


def same_alias_identity(path, stored):
    if not isinstance(stored, dict) or any(field not in stored for field in ALIAS_FIELDS):
        return False
    return alias_identity(path) == {field: stored[field] for field in ALIAS_FIELDS}


def current_app_alias(image):
    """Bind only the current Windows app alias, never a discovered file alias."""
    if os.name != "nt" or same_literal_path(sys.executable, image):
        return None
    try:
        digest_file(sys.executable)
        return None
    except (OSError, ValueError):
        identity = alias_identity(sys.executable)
        if identity["tag"] != APPEXEC_LINK:
            return None
        return {"path": str(Path(sys.executable).absolute()), "identity": identity}


def alias_script(executable):
    return "#!/bin/sh\nexec " + shlex.quote(str(executable)) + ' "$@"\n'


def command_executable(path):
    """Resolve a Chef POSIX python alias to the interpreter it execs."""
    resolved = Path(path).resolve()
    if os.name == "nt" or resolved.name not in ("python", "python3") or not resolved.is_file():
        return resolved
    try:
        text = resolved.read_text(encoding="utf-8")
        target = Path(shlex.split(text.split("exec ", 1)[1].rsplit(' "$@"', 1)[0])[0])
    except (OSError, ValueError, IndexError):
        return resolved
    if text != alias_script(target) or not target.is_absolute() or target.resolve() != Path(sys.executable).resolve():
        return resolved
    return target.resolve()


def launcher_directory(environment=None, cache_root=None):
    """Compute the fixed alias directory without creating a launcher."""
    env = os.environ if environment is None else environment
    executable = Path(sys.executable).absolute()
    if os.name == "nt":
        return executable.parent
    if cache_root is None:
        cache_root = Path(env.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "chef/interpreters"
    key = hashlib.sha256(("launcher-v1\0" + str(executable) + "\0" + sys.version).encode()).hexdigest()[:24]
    return Path(cache_root) / key


def python_environment(environment=None, cache_root=None):
    """Return a child-only PATH; never change the parent environment or Python.

    POSIX distributions can provide either Python command. Put both names for
    this interpreter in front of PATH so child hooks use the same environment.
    The launchers also survive a terminal launcher exiting.
    Existing files are checked, never replaced.
    """
    if sys.version_info < (3, 11):
        raise ValueError("Chef requires Python 3.11 or newer")
    env = dict(os.environ if environment is None else environment)
    executable = Path(sys.executable).absolute()
    if not executable.is_file():
        raise ValueError("the running Python executable is unavailable")
    if os.name == "nt":
        if executable.name.lower() != "python.exe":
            raise ValueError("use a Windows Python installation providing python.exe")
        directory = executable.parent
    else:
        directory = launcher_directory(env, cache_root)
        cache_root = directory.parent
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        for folder in (Path(cache_root).resolve(), directory):
            metadata = folder.lstat()
            if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o022:
                raise ValueError(f"Chef Python cache must be an owned directory without group/other write access: {folder}")
        for name in ("python", "python3"):
            _install_alias(directory / name, executable)
    env["PATH"] = str(directory) + os.pathsep + env.get("PATH", os.defpath)
    return env


def _install_alias(alias, executable):
    directory = alias.parent
    # A symlink through another bin directory can lose pyvenv.cfg discovery.
    # exec the original interpreter path so virtualenv packages stay visible.
    content = alias_script(executable)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{alias.name}-", dir=directory)
    try:
        os.fchmod(descriptor, 0o700)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, alias)
        except FileExistsError:
            pass
    finally:
        os.unlink(temporary)
    metadata = alias.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o022:
        raise ValueError(f"Chef Python alias already exists with another target: {alias}")
    expected = content.encode("utf-8")
    with alias.open("rb") as stream:
        actual = stream.read(len(expected) + 1)
    if actual != expected or not os.access(alias, os.X_OK):
        raise ValueError(f"Chef Python alias already exists with another target: {alias}")
