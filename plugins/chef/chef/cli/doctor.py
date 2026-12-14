"""chef 설치·어댑터 상태 점검. 전역 config 초기화·누락 보완 외에는 읽기 전용이다.

사용: python doctor.py [--runtime claude|codex|grok|hermes] [--json]
  점검: python 스텁, 레지스트리(HAN_ADAPTERS_DIR), 어댑터+local.json 읽기 문제, guard-cases,
        ACTIVE 끊김 의심(닫기 명령은 제안만), local.json vars.unityExe, 저장소 버전과 설치본 버전,
        ~/.codex/agents 에 등록한 chef 역할 사본이 플러그인과 같은지.
  줄 형식: OK|WARN|FAIL <영역>: <내용>. 종료 코드: FAIL 이 있으면 1, 아니면 0.
"""

import argparse
import contextlib
import io
import json
import os
import shlex
import sys

from chef.locations import PLUGIN_ROOT

PLUGIN = str(PLUGIN_ROOT)

from chef.cli import check_guard as check_guard
from chef.cli.grok_doctor import GROK_NATIVE_ROLES, check_grok, grok_chef_hook
from chef.guards import mission as mission_guard
from chef.guards import subagents as subagent_allow
from chef.guards.adapters import normalize_role_policy
from chef.infrastructure.native_inventory import check_versions
from chef.workers.releases import note_install_skew
from chef.workers.codex_registration import check_codex_agents
from chef.workers.preflight import check_worker_roles, expand_roots

SHARED_MISSION_STATE = os.path.join(PLUGIN, "skills", "mission", "scripts", "mission_state.py")
MISSION_STATE = {
    "claude": SHARED_MISSION_STATE,
    "codex": os.path.join(PLUGIN, "codex", "skills", "chef-mission", "scripts", "mission_state.py"),
    "grok": SHARED_MISSION_STATE,
    "hermes": SHARED_MISSION_STATE,
}


class Report:
    def __init__(self):
        self.rows = []

    def add(self, level, area, text):
        self.rows.append({"level": level, "area": area, "text": text})

    @property
    def failed(self):
        return any(row["level"] == "FAIL" for row in self.rows)


def check_python(report):
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = check_guard.doctor()
    detail = " ".join(line.strip() for line in buffer.getvalue().splitlines() if line.strip())
    if code == 0:
        report.add("OK", "python", detail)
    elif sys.version_info >= (3, 11):
        report.add("WARN", "python", detail + " — 직접 실행하는 CLI는 현재 Python으로 runtime.py를 통해 시작한다. Hermes 역할 워커·슬롯 실행기는 자식 훅의 Python 경로를 자동 연결한다")
    else:
        report.add("FAIL", "python", detail)


def check_active(report, adapter, root, runtime):
    try:
        state_dir = mission_guard.state_dir_of(root, adapter)
    except mission_guard.GuardOff as e:
        report.add("FAIL", "active", f"{root}: {e}")
        return
    active = mission_guard.read_active(state_dir)
    if active.corrupt:
        report.add("WARN", "active", f"{root}: ACTIVE 손상 ({mission_guard.active_path_of(state_dir)})")
        return
    if not active.id:
        return
    limit = mission_guard.stale_hours_of(adapter)
    state = mission_guard.staleness(state_dir, active, limit) if limit else None
    if state and state.stale:
        argv = [sys.executable, MISSION_STATE[runtime]]
        if runtime in ("grok", "hermes"):
            argv.extend(["--runtime", runtime])
        argv.extend(["--project", str(root), "--mission", active.id, "close-stale"])
        if os.name == "nt":
            command = "& " + " ".join("'" + part.replace("'", "''") + "'" for part in argv)
        else:
            command = shlex.join(argv)
        report.add(
            "WARN",
            "active",
            f"{root}: {active.id} {mission_guard.stale_text(state)}. 닫을지는 사용자가 정함 — 미리보기: {command} "
            "(닫기는 사용자 승인 뒤 --force-close-stale)",
        )
    else:
        report.add("OK", "active", f"{root}: {active.id} 진행 중")


ROLE_POLICY_MODELS = ("definition", "inherit")
ROLE_POLICY_KEYS = ("model", "noDelegation")
ROLE_POLICY_OVERLAYS = ("claude", "codex", "grok", "hermes")


def role_policy_sources(adapter_path):
    sources = []
    try:
        sources.append(("adapter.json", mission_guard.read_json_file(adapter_path)))
    except (OSError, ValueError):
        return sources
    sources.append(("local.json", mission_guard.read_local(adapter_path, [])))
    return sources


def check_role_policy(report, name, adapter_path):
    for label, source in role_policy_sources(adapter_path):
        if not isinstance(source, dict):
            continue
        entries = role_policy_entries(source)
        for key, policy, present in entries:
            if not present:
                continue
            where = f"{name}: {label} {key}"
            if not isinstance(policy, dict):
                report.add("FAIL", "role-policy", f"{where} 는 객체여야 함")
                continue
            valid = True
            normalized, legacy, saw_legacy = normalize_role_policy(policy)
            if saw_legacy:
                report.add(
                    "WARN",
                    "role-policy",
                    f"{where}.subagents 는 noDelegation 으로 바꿀 것 (값은 반대, 둘 다 있으면 noDelegation 우선)",
                )
                if not isinstance(legacy, bool):
                    report.add(
                        "FAIL",
                        "role-policy",
                        f"{where}.subagents 는 true/false 여야 함 ({legacy!r})",
                    )
                    valid = False
            if "model" in normalized and normalized["model"] not in ROLE_POLICY_MODELS:
                report.add(
                    "FAIL",
                    "role-policy",
                    f"{where}.model 은 {'/'.join(ROLE_POLICY_MODELS)} 중 하나여야 함 ({normalized['model']!r})",
                )
                valid = False
            if "noDelegation" in normalized and not isinstance(normalized["noDelegation"], bool):
                report.add(
                    "FAIL",
                    "role-policy",
                    f"{where}.noDelegation 은 true/false 여야 함 ({normalized['noDelegation']!r})",
                )
                valid = False
            for unknown in sorted(key for key in normalized if key not in ROLE_POLICY_KEYS):
                report.add("WARN", "role-policy", f"{where}: 알 수 없는 키 {unknown!r} 무시")
                valid = False
            if valid:
                report.add(
                    "OK",
                    "role-policy",
                    f"{where}: {json.dumps(normalized, ensure_ascii=False, sort_keys=True)}",
                )


def role_policy_entries(source, prefix=""):
    entries = [(prefix + "rolePolicy", source.get("rolePolicy"), "rolePolicy" in source)]
    for key, names in (("runtimes", ROLE_POLICY_OVERLAYS), ("platforms", ("windows", "macos", "linux"))):
        overlays = source.get(key)
        if not isinstance(overlays, dict):
            continue
        for name in names:
            overlay = overlays.get(name)
            if isinstance(overlay, dict):
                entries.extend(role_policy_entries(overlay, prefix + key + "." + name + "."))
    return entries


def check_agent_allow(report, name, adapter, runtime):
    patterns, problem = subagent_allow.allow_patterns(adapter)
    if problem:
        report.add("WARN", "agent-allow", f"{name}: {problem}")
        return
    if patterns is None:
        return
    blocked = [
        role
        for role in subagent_allow.role_names(adapter, runtime)
        if not subagent_allow.allows(patterns, role)
    ]
    if blocked:
        report.add(
            "WARN",
            "agent-allow",
            f"{name}: agents.allow 가 역할의 실제 파견 이름을 막음: {', '.join(blocked)} (허용 패턴: {', '.join(patterns)})",
        )
    else:
        report.add(
            "OK",
            "agent-allow",
            f"{name}: 역할의 실제 파견 이름이 모두 허용됨 (허용 패턴: {', '.join(patterns)})",
        )


def check_adapter(report, name, adapter_path, roots, runtime):
    if not os.path.isfile(adapter_path):
        report.add("FAIL", "adapter", f"{name}: adapter.json 없음 ({adapter_path})")
        return
    problems = []
    try:
        adapter = mission_guard.load_adapter(adapter_path, problems, runtime=runtime)
    except (mission_guard.GuardOff, OSError, ValueError) as e:
        report.add("FAIL", "adapter", f"{name}: 읽기 실패 ({e})")
        return
    for problem in sorted(set(problems)):
        report.add("WARN", "adapter", f"{name}: {problem}")
    if not problems:
        report.add("OK", "adapter", f"{name}: {adapter_path}")
    check_role_policy(report, name, adapter_path)
    check_agent_allow(report, name, adapter, runtime)
    check_worker_roles(report, name, adapter, roots, runtime)
    cases = os.path.join(os.path.dirname(adapter_path), "guard-cases.json")
    if os.path.isfile(cases):
        try:
            mismatches, errors, guard_problems = check_guard.evaluate(adapter_path, cases, runtime)
        except (mission_guard.GuardOff, OSError, ValueError) as e:
            report.add("FAIL", "guard-cases", f"{name}: 읽기 실패 ({e})")
        else:
            level = "FAIL" if mismatches or errors else ("WARN" if guard_problems else "OK")
            report.add(
                level,
                "guard-cases",
                f"{name}: mismatches={len(mismatches)} errors={len(errors)} problems={len(guard_problems)}",
            )
    else:
        report.add("WARN", "guard-cases", f"{name}: guard-cases.json 없음 — 가드 규칙 회귀를 못 봄")
    unity = (adapter.get("vars") or {}).get("unityExe")
    if isinstance(unity, str) and unity:
        report.add(
            "OK" if os.path.isfile(unity) else "FAIL",
            "unity",
            f"{name}: vars.unityExe {'있음' if os.path.isfile(unity) else '없음'} ({unity})",
        )
    names = (adapter.get("slots") or {}).get("names") or []
    if len(names) > 3:
        report.add(
            "OK", "slots", f"{name}: slots.names {len(names)}개(새 어댑터 권장 2~3개, 있는 슬롯은 그대로 둠)"
        )
    for root in expand_roots(roots):
        if os.path.isdir(root):
            check_active(report, adapter, root, runtime)


def check_registry(report, runtime):
    project = (os.environ.get("CLAUDE_PROJECT_DIR") if runtime == "claude" else "") or os.getcwd()
    located = None
    try:
        located = mission_guard.find_adapter({"cwd": project, "han_runtime": runtime})
    except mission_guard.AdapterNotFound:
        report.add("OK", "project", "현재 폴더에 선택된 프로젝트 없음 — 프로젝트 준비 상태는 미검사")
    except (mission_guard.GuardOff, OSError, ValueError) as error:
        report.add("FAIL", "adapter", f"현재 프로젝트: {error}")

    if located is not None:
        from chef.infrastructure import configuration
        from chef.infrastructure.errors import UsageError
        from chef.slots.configuration import Config

        try:
            adapter = configuration.read_adapter(located.adapter_path, runtime, project=located.project)
            if adapter.get("slots", {}).get("enabled"):
                Config(located, adapter, runtime)
        except (UsageError, ValueError, OSError) as error:
            report.add("FAIL", "project", str(error))

    def check_current():
        if located is not None:
            check_adapter(report, "현재 프로젝트", located.adapter_path, [located.project], runtime)

    registry = mission_guard.resolve_registry(runtime, project=project)
    if not registry.path:
        check_current()
        report.add("OK", "registry", "외부 레지스트리 미설정 — 선택 기능이며 현재 프로젝트는 공통 탐색 규칙으로 점검")
        return
    if not os.path.isdir(registry.path):
        check_current()
        optional = registry.source == "hermesHome"
        report.add("OK" if optional else "FAIL", "registry",
                   f"{'선택 기본 레지스트리 미생성' if optional else '폴더 없음'}: {registry.path} (출처 {registry.source})")
        return
    try:
        entries = mission_guard.load_registry(registry.path)
    except mission_guard.GuardOff as error:
        check_current()
        report.add("FAIL", "registry", str(error))
        return
    report.add("OK" if entries else "WARN", "registry",
               f"{registry.path} (출처 {registry.source}) 항목 {len(entries)}개")
    from chef.guards.slot_binding import selection_warnings

    for kind, names in selection_warnings(entries):
        label = "같은 폴더에 어댑터가 동률로 맞음" if kind == "tie" else "슬롯마다 복사된 것으로 보이는 어댑터"
        report.add("WARN", "registry", label + ": " + ", ".join(names))
    current_path = os.path.normcase(os.path.abspath(located.adapter_path)) if located else None
    current_checked = False
    for entry in entries:
        adapter_path = os.path.join(registry.path, entry["adapter"], "adapter.json")
        roots = list(entry["roots"])
        if os.path.normcase(os.path.abspath(adapter_path)) == current_path:
            current_checked = True
            if located.project not in roots:
                roots.insert(0, located.project)
        check_adapter(report, entry["adapter"], adapter_path, roots, runtime)
    if not current_checked:
        check_current()


def check_global_config(report):
    from chef.workers import config_cli, role_settings

    try:
        result = role_settings.ensure_global(repair=True)
        report.add("OK", "global-config", f"{result['path']} ({result['status']}); shared by Claude, Codex and Grok")
        rows = config_cli.inspect()["roles"]
        changed = [runtime + ":" + role for runtime, roles in rows.items() for role, value in roles.items()
                   if value.get("nativeSyncRequired") or value.get("nativeObservationRequired")]
        if changed:
            report.add("WARN", "model-settings", "Native settings differ from the global file: " + ", ".join(changed)
                       + "; use the same-service CLI, or sync Codex roles and reload the session")
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        report.add("FAIL", "global-config", str(error))


def run(runtime):
    report = Report()
    check_global_config(report)
    check_python(report)
    try:
        check_registry(report, runtime)
    except Exception as e:  # 점검 도구는 끝까지 출력
        report.add("FAIL", "registry", f"내부 오류 {type(e).__name__}: {e}")
    check_versions(report, runtime)
    note_install_skew(report)
    try:
        if runtime == "codex":
            check_codex_agents(report)
    except OSError as e:
        report.add("WARN", "codex-agents", f"점검 실패 {type(e).__name__}: {e}")
    if runtime == "grok":
        check_grok(report)
    return report


def main(argv=None, runtime="claude"):
    with contextlib.suppress(AttributeError):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="chef doctor (전역 config 초기화 외에는 읽기 전용)")
    parser.add_argument("--runtime", choices=("claude", "codex", "grok", "hermes"), default=runtime)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = run(args.runtime)
    if args.json:
        print(json.dumps({"ok": not report.failed, "rows": report.rows}, ensure_ascii=False, indent=1))
    else:
        for row in report.rows:
            print(f"{row['level']} {row['area']}: {row['text']}")
        print("결과: " + ("FAIL 있음" if report.failed else "정적 점검 완료. WARN과 onboard 결과를 확인한다. 실제 파견은 미검증"))
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
