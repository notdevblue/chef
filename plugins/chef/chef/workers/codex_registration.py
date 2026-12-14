"""First-install Codex role registration that never overwrites user files."""

import os
import re
import tempfile
import tomllib
from pathlib import Path

from chef.infrastructure import user_config
from chef.infrastructure.native_inventory import codex_home
from chef.locations import PLUGIN_ROOT
from chef.workers import role_settings

RESTART = "Restart the Codex session so newly registered roles are loaded."


def agents_directory():
    return Path(codex_home()) / "agents"


def state(target):
    """Return missing, registered or a conflict reason; symlinks are never followed."""
    if target.is_symlink():
        return "conflict: symlink"
    if not os.path.lexists(target):
        return "missing"
    if not target.is_file():
        return "conflict: not a regular file"
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
        if (data.get("name") != "chef:" + target.stem.removeprefix("chef-")
                or not all(isinstance(data.get(key), str) and data[key].strip()
                           for key in ("description", "developer_instructions"))):
            return "conflict: unexpected or incomplete role definition"
    except (OSError, ValueError):
        return "conflict: unreadable role definition"
    return "registered"


def create_exclusive(target, text):
    """Write a temp file, then hard-link it into place; the link fails if target exists."""
    descriptor, name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=target.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(text.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _preferences():
    path = user_config.path()
    return path.read_bytes() if path.exists() else None


def register(render):
    """Add only missing Chef roles using effective global settings."""
    directory = agents_directory()
    result = {"directory": str(directory), "added": [], "existing": [], "conflicts": [],
              "reloadRequired": False, "instruction": RESTART}
    if directory.is_symlink() or (os.path.lexists(directory) and not directory.is_dir()):
        result["conflicts"].append({"path": str(directory), "reason": "agents directory must be a real directory"})
        return result
    role_settings.ensure_global()
    before = _preferences()
    prepared = role_settings.layers()
    aliases = {}
    for file in directory.glob("*.toml"):
        if file.is_symlink() or not file.is_file():
            continue
        try:
            alias = tomllib.loads(file.read_text(encoding="utf-8")).get("name")
        except (OSError, ValueError):
            continue
        if isinstance(alias, str):
            aliases.setdefault(alias, []).append(file)
    planned = []
    for role in role_settings.ROLES:
        name = "chef-" + role + ".toml"
        target = directory / name
        if any(path != target for path in aliases.get("chef:" + role, ())):
            result["conflicts"].append({"path": str(target), "reason": "role already defined in another file"})
            continue
        found = state(target)
        if found == "registered":
            result["existing"].append(str(target))
        elif found != "missing":
            result["conflicts"].append({"path": str(target), "reason": found[len("conflict: "):]})
        else:
            source = (PLUGIN_ROOT / "codex/agents" / name).read_text(encoding="utf-8")
            planned.append((target, render("codex", source, role_settings.resolve("codex", role, prepared=prepared))))
    if _preferences() != before:
        raise ValueError("global preferences changed during native role registration; retry")
    if planned:
        directory.mkdir(parents=True, exist_ok=True)
        if directory.is_symlink():
            raise ValueError("agents directory changed during registration: " + str(directory))
    for target, text in planned:
        try:
            create_exclusive(target, text)
        except FileExistsError:
            result["conflicts"].append({"path": str(target), "reason": "created concurrently; left untouched"})
            continue
        result["added"].append(str(target))
    result["reloadRequired"] = bool(result["added"])
    if result["existing"]:
        result["note"] = "Existing files were not modified; use sync-native to align their model fields."
    return result


CODEX_ROLE_NAME = re.compile(r"""^name\s*=\s*(?:"([^"\n]*)"|'([^'\n]*)')""", re.MULTILINE)
TOML_TABLE_LINE = re.compile(r"^\s*\[", re.MULTILINE)


def read_role_text(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, ValueError):
        return ""


def role_name_by_pattern(text):
    table = TOML_TABLE_LINE.search(text)
    top_level = text[: table.start()] if table else text
    found = CODEX_ROLE_NAME.search(top_level)
    if not found:
        return ""
    return found.group(1) or found.group(2) or ""


def role_name(text):
    try:
        name = tomllib.loads(text).get("name")
    except tomllib.TOMLDecodeError:
        return role_name_by_pattern(text)
    if isinstance(name, str):
        return name
    return ""


def role_files(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(
        name
        for name in os.listdir(folder)
        if name.endswith(".toml") and os.path.isfile(os.path.join(folder, name))
    )


def find_shipped_role(shipped, name, file):
    if name:
        if name in shipped:
            return name
        return None
    for key, (shipped_file, _) in shipped.items():
        if shipped_file == file:
            return key
    return None


def check_codex_agents(report):
    registered_dir = os.path.join(codex_home(), "agents")
    source_dir = os.path.join(PLUGIN_ROOT, "codex", "agents")
    shipped = {}
    for file in role_files(source_dir):
        text = read_role_text(os.path.join(source_dir, file))
        shipped[role_name(text) or file] = (file, text)
    stale, extra, registered = [], [], set()
    for file in role_files(registered_dir):
        text = read_role_text(os.path.join(registered_dir, file))
        name = role_name(text)
        if not file.startswith("chef-") and not name.startswith(("chef_", "chef:")):
            continue
        key = find_shipped_role(shipped, name, file)
        if key is None:
            extra.append(file)
        else:
            registered.add(key)
            if shipped[key][1] != text:
                stale.append(file)
    where = f"{registered_dir} (비교 기준 {source_dir})"
    if not (extra or registered):
        report.add(
            "WARN",
            "codex-agents",
            f"{where}: 첫 조사 역할 미등록 — config register-native --runtime codex 실행 후 새 세션을 연다",
        )
        return
    missing = sorted(key for key in shipped if key not in registered)
    detail = f"{where}: 플러그인 역할 {len(shipped)}개 중 {len(registered)}개 등록"
    if stale:
        detail += f" — 낡은 등록(플러그인 사본과 내용이 다름): {', '.join(stale)}"
    if missing:
        detail += f" — 빠진 역할: {', '.join(missing)}"
    if extra:
        detail += f" — 플러그인에 없는 chef 역할 파일: {', '.join(extra)}"
    if stale or missing:
        detail += " — 플러그인 codex/agents 의 chef 역할을 모두 다시 복사해 갱신"
    report.add("WARN" if stale or extra or missing else "OK", "codex-agents", detail)
