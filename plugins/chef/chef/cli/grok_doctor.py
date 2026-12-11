"""Grok installation checks follow the plugin Grok installed, not the copy that is running."""

import json
import os
import shutil
import subprocess

from chef.infrastructure.native_inventory import version_relation
from chef.infrastructure.paths import canonical_path
from chef.locations import PLUGIN_ROOT

PLUGIN = str(PLUGIN_ROOT)
GROK_NATIVE_ROLES = ("researcher", "dev-small", "dev-medium", "verifier", "code-reviewer", "reviewer-small")


def read_json(path):
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def grok_chef_hook(entry):
    source = entry.get("source")
    source_path = ""
    if isinstance(source, dict):
        if source.get("type") == "plugin" and source.get("plugin_name") == "chef":
            return True
        source_path = source.get("path", "")
    paths = [str(entry.get("target") or ""), str(source_path)]
    for path in paths:
        normalized = "/" + "/".join(part for part in path.replace("\\", "/").lower().split("/") if part)
        if "/chef/hooks/" in normalized or "/chef/grok/" in normalized or "/hooks/chef" in normalized:
            return True
    return False


def same_grok_path(left, right):
    if not isinstance(left, str) or not isinstance(right, str) or not left or not right:
        return False
    try:
        return canonical_path(left) == canonical_path(right)
    except OSError:
        return False


def grok_record_path(row):
    path = row.get("path") if isinstance(row, dict) else ""
    if not isinstance(path, str):
        return ""
    return path.strip()


def grok_chef_records(rows, *, marketplace):
    """Chef rows from a plugin list or an inspect plugins array. None means unreadable."""
    if not isinstance(rows, list):
        return None
    selected = []
    for row in rows:
        if not isinstance(row, dict) or row.get("name") != "chef":
            continue
        if marketplace is not None and row.get("marketplace") != marketplace:
            continue
        selected.append(row)
    return selected


def grok_manifest_version(root):
    try:
        value = read_json(os.path.join(root, ".grok-plugin", "plugin.json")).get("version")
    except (OSError, ValueError):
        return ""
    return value.strip() if isinstance(value, str) else ""


def running_grok_version():
    return grok_manifest_version(PLUGIN)


def installed_grok_version(row, root):
    value = row.get("version") if isinstance(row, dict) else None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return grok_manifest_version(root) if root else ""


def grok_record_disabled(row):
    if row.get("enabled") is False:
        return True
    status = row.get("status")
    return isinstance(status, str) and status.casefold() == "disabled"


def resolve_grok_install(listed, inspection):
    """Grok이 설치하고 켠 chef. 점검을 실행 중인 사본의 폴더는 기준이 아니다."""
    found = {"root": "", "version": "", "problem": ""}
    rows = grok_chef_records(listed, marketplace="chef")
    if rows is None:
        found["problem"] = "unread"
        return found
    plugins = inspection.get("plugins") if isinstance(inspection, dict) else None
    inspected = grok_chef_records(plugins if isinstance(plugins, list) else [], marketplace=None)
    if not rows:
        found["problem"] = "missing"
        return found
    if len(rows) != 1:
        found["problem"] = "duplicate"
        return found
    root = grok_record_path(rows[0])
    if not root:
        found["problem"] = "missing"
        return found
    found["root"] = root
    found["version"] = installed_grok_version(rows[0], root)
    if len(inspected) != 1 or not same_grok_path(grok_record_path(inspected[0]), root):
        found["problem"] = "conflict"
        return found
    if grok_record_disabled(rows[0]) or inspected[0].get("enabled") is not True:
        found["problem"] = "disabled"
    return found


GROK_INSTALL_PROBLEMS = {
    "unread": "grok plugin list 를 읽지 못함",
    "missing": "Grok 플러그인 목록에 chef 없음",
    "duplicate": "chef 설치가 둘 이상",
    "conflict": "inspect 가 고른 chef 경로가 설치된 플러그인과 다름",
    "disabled": "chef 가 꺼져 있음",
}


def check_grok_agents(report, inspection, root):
    expected = {
        f"chef:{role}": os.path.join(root, "grok", "agents", f"{role}.md") if root else ""
        for role in GROK_NATIVE_ROLES
    }
    agents = inspection.get("agents")
    discovered = {}
    if isinstance(agents, list):
        for entry in agents:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                discovered.setdefault(entry["name"], []).append(entry)
    missing = sorted(set(expected) - set(discovered))
    wrong_source = []
    for name, path in expected.items():
        entries = discovered.get(name, [])
        if not entries:
            continue
        source = entries[0].get("source")
        source_path = source.get("path", "") if isinstance(source, dict) else ""
        if len(entries) != 1 or not same_grok_path(source_path, path):
            wrong_source.append(name)
    unexpected = sorted(name for name in discovered if name.startswith("chef:") and name not in expected)
    level = "OK"
    detail = f"native 역할 검색 {len(expected) - len(missing) - len(wrong_source)}/{len(expected)}개"
    for label, names in (
        ("없음", missing),
        ("원본 경로 불일치·중복", wrong_source),
        ("예상 밖 역할", unexpected),
    ):
        if names:
            level = "WARN"
            detail += f" — {label}: {', '.join(names)}"
    detail += " — 검색 결과는 파견·모델·effort 실행 검증이 아님"
    report.add(level, "grok-agents", detail)


def check_grok_native(report, install):
    problem = install["problem"]
    level = "WARN" if problem else "OK"
    detail = f"선택된 chef 경로·활성 상태 {level}"
    if install["root"]:
        detail += f" — Grok 설치 {install['root']}"
    if problem:
        detail += " — " + GROK_INSTALL_PROBLEMS[problem]
    report.add(level, "grok-native", detail)


def check_grok_version(report, install):
    if not install["root"]:
        return
    running = running_grok_version()
    installed = install["version"]
    relation = version_relation(running, installed)
    if relation == "unknown":
        report.add("WARN", "version", "Grok chef 실행 버전과 설치 버전을 비교하지 못함")
        return
    level = "OK" if relation == "match" else "WARN"
    report.add(level, "version", f"Grok chef 실행 {running} / 설치 {installed}")


def read_grok_plugin_list(executable):
    try:
        result = subprocess.run(
            [executable, "plugin", "list", "--json"],
            capture_output=True, text=True, encoding="utf-8", timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    try:
        return json.loads(result.stdout)
    except ValueError:
        return None


def check_grok(report):
    executable = shutil.which("grok")
    if not executable:
        report.add("FAIL", "grok-cli", "PATH 에 Grok 실행 파일 없음")
        return
    try:
        version = subprocess.run(
            [executable, "--version"], capture_output=True, text=True, encoding="utf-8", timeout=10
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        report.add("FAIL", "grok-cli", f"{executable}: 버전 조회 실패 ({type(exc).__name__})")
        return
    if version.returncode:
        report.add("FAIL", "grok-cli", f"{executable}: 버전 조회 종료 코드 {version.returncode}")
        return
    report.add("OK", "grok-cli", f"{executable}: {version.stdout.strip()}")
    try:
        result = subprocess.run(
            [executable, "inspect", "--json"], capture_output=True, text=True, encoding="utf-8", timeout=10
        )
        if result.returncode:
            report.add(
                "WARN", "grok-registration", f"inspect 종료 코드 {result.returncode} — 등록 상태 확인 못 함"
            )
            return
        inspection = json.loads(result.stdout)
        if not isinstance(inspection, dict):
            raise ValueError("inspect JSON object 필요")
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        report.add("WARN", "grok-registration", f"inspect 확인 실패 ({type(exc).__name__})")
        return
    skills = inspection.get("skills")
    discovered = set()
    if isinstance(skills, list):
        discovered = {
            entry.get("name")
            for entry in skills
            if isinstance(entry, dict) and isinstance(entry.get("name"), str)
        }
    skill_root = os.path.join(PLUGIN, "grok", "skills")
    expected = {
        name for name in os.listdir(skill_root) if os.path.isfile(os.path.join(skill_root, name, "SKILL.md"))
    }
    expected -= {"chef-watch", "chef-handoff"}
    missing = sorted(expected - discovered)
    level = "OK"
    detail = f"스킬 검색 {len(expected & discovered)}/{len(expected)}개"
    if missing:
        level = "WARN"
        detail += f" — 없음: {', '.join(missing)}"
    report.add(level, "grok-skills", detail)
    install = resolve_grok_install(read_grok_plugin_list(executable), inspection)
    check_grok_agents(report, inspection, install["root"])
    check_grok_native(report, install)
    check_grok_version(report, install)
    hooks = inspection.get("hooks")
    registered = []
    if isinstance(hooks, list):
        registered = [entry for entry in hooks if isinstance(entry, dict) and grok_chef_hook(entry)]
    level = "WARN"
    if registered:
        level = "OK"
    report.add(level, "grok-hooks", f"chef 훅 검색 {len(registered)}개 — 검색 결과는 로드·실행 검증이 아님")
    trusted = inspection.get("projectTrusted")
    level, trust_text = "WARN", "확인 못 함"
    if trusted is True:
        level, trust_text = "OK", "신뢰됨"
    elif trusted is False:
        trust_text = "신뢰 안 됨"
    report.add(level, "grok-trust", f"현재 폴더 {trust_text} — 훅별 신뢰·활성·실행 여부는 별도 확인 필요")
    report.add(
        "WARN",
        "grok-capabilities",
        "슬롯 실행은 Grok 기본 압축 설정 사용 — Claude·Codex slots.autocompact 옵션은 전달하지 않음. 하위 에이전트 상태는 저장된 metadata·lifecycle 기준",
    )
