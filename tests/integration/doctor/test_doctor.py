"""Doctor checks role routes and the shared config without dispatch."""
import json
import os
from pathlib import Path

import pytest
from chef.cli import doctor

def make_isolated_codex_home(tmp_path, monkeypatch):
    from chef.infrastructure import user_config

    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "home/.chef/config.json")

@pytest.fixture(autouse=True)
def isolated_codex_home(tmp_path, monkeypatch):
    return make_isolated_codex_home(tmp_path, monkeypatch)

def registered_workers(runtime):
    from chef.infrastructure import user_config

    path = user_config.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"workers": {"runtimes": [runtime],
        "profiles": {"chosen": {"runtime": runtime}}}}), encoding="utf-8")

def make_registry(tmp_path):
    adapters = tmp_path / "adapters"
    project_adapter = adapters / "t"
    project_adapter.mkdir(parents=True)
    main = tmp_path / "main"
    (main / "state").mkdir(parents=True)
    adapter = {"schema": 1, "project": "T", "paths": {"vcsRoot": ".", "stateDir": "state"},
               "guard": {"deny": [{"pattern": "^p4 submit", "reason": "no"}]}}
    (project_adapter / "adapter.json").write_text(json.dumps(adapter), encoding="utf-8")
    (project_adapter / "guard-cases.json").write_text(
        json.dumps([{"expect": "deny", "command": "p4 submit"}]), encoding="utf-8")
    (adapters / "projects.json").write_text(json.dumps([{"adapter": "t", "roots": [str(main)]}]), encoding="utf-8")
    return adapters, main

def write_role_policy(adapters, adapter_extra=None, local=None):
    path = adapters / "t" / "adapter.json"
    adapter = json.loads(path.read_text(encoding="utf-8"))
    adapter.update(adapter_extra or {})
    path.write_text(json.dumps(adapter), encoding="utf-8")
    if local is not None:
        (adapters / "t" / "local.json").write_text(json.dumps(local), encoding="utf-8")

def levels(report, area):
    return [row["level"] for row in report.rows if row["area"] == area]

def bind_slot_role(tmp_path, runtime, problem):
    slot = tmp_path / "slots" / "north"
    folder = slot / (".codex/agents" if runtime == "codex" else f".{runtime}/agents")
    folder.mkdir(parents=True)
    path = folder / ("reader.toml" if runtime == "codex" else "reader.md")
    path.write_text('developer_instructions = "Read assigned inputs and report evidence."\n' if runtime == "codex"
                    else '---\nmodel: inherit\neffort: high\n---\nRead assigned inputs and report evidence.\n',
                    encoding="utf-8")
    (slot / ".chef").mkdir()
    (slot / ".chef" / "binding.json").write_text(json.dumps({
        "schema": 1, "registry": str(tmp_path / "adapters"), "slot": "north",
        "project": str(tmp_path / "main"), "adapter": "t",
        "adapterPath": str(tmp_path / "adapters/t/adapter.json"),
    }), encoding="utf-8")
    relative = path.relative_to(slot).as_posix()
    template = "{unknown}/" + path.name if problem == "malformed" else "{slot}/" + relative
    if problem == "missing":
        path.unlink()
    return template

def synthetic_role(tmp_path, runtime, text=None):
    path = tmp_path / ("analysis.toml" if runtime == "codex" else "analysis.md")
    if text is None:
        text = ('developer_instructions = "Read assigned inputs and report evidence."\n' if runtime == "codex"
                else '---\nmodel: inherit\neffort: high\n---\nRead assigned inputs and report evidence.\n')
    path.write_text(text, encoding="utf-8")
    return path

from tests.support import scenario

def test_doctor_role_readiness_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_doctor_catches_missing_custom_role_even_when_guards_pass', [{'runtime': runtime} for runtime in ['claude', 'codex', 'grok']]),
        ('test_doctor_checks_effective_local_runtime_role_mapping_without_writing', [{'runtime': runtime} for runtime in ['claude', 'codex', 'grok']]),
        ('test_doctor_rejects_unusable_role_paths_and_instructions', [{'runtime': runtime, 'problem': problem} for runtime in ['claude', 'codex', 'grok'] for problem in ['missing', 'relative', 'directory', 'malformed', 'empty']]),
        ('test_doctor_respects_explicit_review_route_and_checks_other_declared_paths', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('doctor_role_readiness_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    isolated_codex_home = make_isolated_codex_home(tmp_path, monkeypatch)
                    if case_id == 'test_doctor_catches_missing_custom_role_even_when_guards_pass':
                        runtime = values['runtime']
                        registered_workers(runtime)
                        adapters, _ = make_registry(tmp_path)
                        write_role_policy(adapters, {"roles": {"research": "analysis-role"}})
                        report = doctor.Report()
                        doctor.check_adapter(report, "t", str(adapters / "t/adapter.json"), [], runtime)
                        assert levels(report, "guard-cases") == ["OK"]
                        assert levels(report, "worker-roles").count("FAIL") == 1
                        assert any("analysis-role" in row["text"] and "target runtime definition" in row["text"]
                                   for row in report.rows if row["level"] == "FAIL")
                    if case_id == 'test_doctor_checks_effective_local_runtime_role_mapping_without_writing':
                        runtime = values['runtime']
                        adapters, _ = make_registry(tmp_path)
                        path = synthetic_role(tmp_path, runtime)
                        local = {"runtimes": {runtime: {"roles": {"research": "analysis-role"},
                                 "workers": {"roleDefinitions": {runtime: {"analysis-role": str(path)}}}}}}
                        write_role_policy(adapters, local=local)
                        local_path = adapters / "t/local.json"
                        before = local_path.read_bytes(), path.read_bytes()
                        report = doctor.Report()
                        doctor.check_adapter(report, "t", str(adapters / "t/adapter.json"), [], runtime)
                        assert not report.failed
                        assert any("analysis-role" in row["text"] for row in report.rows if row["area"] == "worker-roles")
                        assert before == (local_path.read_bytes(), path.read_bytes())
                    if case_id == 'test_doctor_rejects_unusable_role_paths_and_instructions':
                        runtime = values['runtime']
                        problem = values['problem']
                        registered_workers(runtime)
                        path = synthetic_role(tmp_path, runtime)
                        if problem == "missing":
                            path.unlink()
                        elif problem == "relative":
                            path = Path("analysis.toml")
                        elif problem == "directory":
                            path = tmp_path
                        elif problem == "malformed":
                            path.write_text("invalid role definition", encoding="utf-8")
                        elif problem == "empty":
                            synthetic_role(tmp_path, runtime, 'developer_instructions = ""' if runtime == "codex" else '---\n---\n')
                        adapter = {"roles": {"research": "analysis-role"},
                                   "workers": {"roleDefinitions": {runtime: {"analysis-role": str(path)}}}}
                        report = doctor.Report()
                        doctor.check_worker_roles(report, "sample", adapter, [], runtime)
                        assert report.failed
                    if case_id == 'test_doctor_respects_explicit_review_route_and_checks_other_declared_paths':
                        path = synthetic_role(tmp_path, "claude")
                        adapter = {"roles": {"review": "auditor"}, "workers": {
                            "roleRouting": {"code-reviewer": {"runtime": "claude"}},
                            "roleDefinitions": {"claude": {"auditor": str(path)}}}}
                        report = doctor.Report()
                        doctor.check_worker_roles(report, "sample", adapter, [], "codex")
                        assert not report.failed
                        adapter["workers"]["roleDefinitions"]["grok"] = {"unused-alternative": str(tmp_path / "missing.md")}
                        report = doctor.Report()
                        doctor.check_worker_roles(report, "sample", adapter, [], "codex")
                        assert not report.failed
                        assert any("grok/unused-alternative" in row["text"] for row in report.rows if row["level"] == "WARN")

def test_doctor_role_readiness_2(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_doctor_creates_and_completes_only_the_shared_config', [{}]),
        ('test_doctor_reports_invalid_config_without_resetting_it', [{}]),
        ('test_in_tree_project_does_not_require_an_external_registry', [{'runtime': runtime} for runtime in ['claude', 'codex', 'grok']]),
        ('test_doctor_accepts_shared_slot_role_templates',
         [{'runtime': runtime, 'problem': problem} for runtime in ['claude', 'codex', 'grok']
          for problem in ['ok', 'missing', 'malformed', 'unbound']]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('doctor_role_readiness_2', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    isolated_codex_home = make_isolated_codex_home(tmp_path, monkeypatch)
                    if case_id == 'test_doctor_creates_and_completes_only_the_shared_config':
                        from chef.infrastructure import user_config

                        path = tmp_path / "preferences/config.json"
                        monkeypatch.setattr(user_config, "path", lambda: path)
                        report = doctor.Report()
                        doctor.check_global_config(report)
                        assert levels(report, "global-config") == ["OK"]
                        value = json.loads(path.read_text(encoding="utf-8"))
                        value["workers"]["roles"]["dev-small"]["codex"]["model"] = "chosen-model"
                        del value["workers"]["roles"]["dev-small"]["codex"]["effort"]
                        path.write_text(json.dumps(value), encoding="utf-8")
                        report = doctor.Report()
                        doctor.check_global_config(report)
                        assert levels(report, "global-config") == ["OK"]
                        assert "completed" in next(row["text"] for row in report.rows if row["area"] == "global-config")
                        assert user_config.read()["workers"]["roles"]["dev-small"]["codex"] == {"model": "chosen-model", "effort": "high"}
                    if case_id == 'test_doctor_reports_invalid_config_without_resetting_it':
                        from chef.infrastructure import user_config

                        path = tmp_path / "config.json"
                        path.write_text("broken JSON", encoding="utf-8")
                        monkeypatch.setattr(user_config, "path", lambda: path)
                        report = doctor.Report()
                        doctor.check_global_config(report)
                        assert levels(report, "global-config") == ["FAIL"]
                        assert path.read_text(encoding="utf-8") == "broken JSON"
                    if case_id == 'test_in_tree_project_does_not_require_an_external_registry':
                        runtime = values['runtime']
                        from chef.guards.adapters import adapter_relatives
                        from chef.guards.contracts import USER_CONFIG_ENV

                        for variable in ("HAN_ADAPTERS_DIR", "HAN_REPO", "CLAUDE_PROJECT_DIR", USER_CONFIG_ENV):
                            monkeypatch.delenv(variable, raising=False)
                        monkeypatch.chdir(tmp_path)
                        adapter = tmp_path.joinpath(*adapter_relatives(runtime)[0])
                        adapter.parent.mkdir(parents=True)
                        adapter.write_text(json.dumps({"schema": 1, "project": "Garden", "paths": {"stateDir": "state"}}), encoding="utf-8")
                        report = doctor.Report()
                        doctor.check_registry(report, runtime)
                        assert not report.failed
                        assert any(row["area"] == "adapter" and row["level"] == "OK" for row in report.rows)
                        assert levels(report, "registry") == ["OK"]
                    if case_id == 'test_doctor_accepts_shared_slot_role_templates':
                        runtime = values['runtime']
                        problem = values['problem']
                        registered_workers(runtime)
                        adapters, _ = make_registry(tmp_path)
                        template = bind_slot_role(tmp_path, runtime, problem)
                        write_role_policy(adapters, {"workers": {"roleDefinitions": {
                            runtime: {"researcher": template}}}})
                        roots = [] if problem == "unbound" else [str(tmp_path / "slots" / "*")]
                        report = doctor.Report()
                        doctor.check_adapter(report, "t", str(adapters / "t/adapter.json"), roots, runtime)
                        failed = report.failed or any(
                            row["level"] == "WARN" and row["area"] == "worker-roles" and "{slot}" not in row["text"]
                            for row in report.rows)
                        unbound = any(row["level"] == "WARN" and "{slot}" in row["text"] for row in report.rows)
                        assert failed == (problem in ("missing", "malformed"))
                        assert not unbound

def test_doctor_reports_adapter_level_warnings_once(tmp_path, monkeypatch):
    registered_workers("codex")
    adapters, main = make_registry(tmp_path)
    slots = []
    for name in ("north", "south"):
        slot = tmp_path / "slots" / name
        (slot / ".chef").mkdir(parents=True)
        (slot / ".chef" / "binding.json").write_text(json.dumps({
            "schema": 1, "registry": str(adapters), "slot": name, "project": str(main),
            "adapter": "t", "adapterPath": str(adapters / "t/adapter.json")}), encoding="utf-8")
        slots.append(str(slot))
    write_role_policy(adapters, {"requiredDocsCap": 8, "workers": {"readOnlyQueries": {"lane": {
        "command": ["{slot}/query.py"], "authorityFiles": {"{slot}/policy.json": "generated"}}}}})
    monkeypatch.setenv("HAN_ADAPTERS_DIR", str(adapters))
    report = doctor.Report()
    doctor.check_adapter(report, "t", str(adapters / "t/adapter.json"), [str(main), *slots], "codex")
    texts = [row["text"] for row in report.rows if row["area"] == "worker-roles"]
    slot_warns = [text for text in texts if "{slot}" in text]
    assert not slot_warns
    monkeypatch.chdir(slots[0])
    bound = doctor.Report()
    doctor.check_registry(bound, "codex")
    from chef.infrastructure.configuration import read_workspace
    loaded = read_workspace(slots[0], "codex")[1]
    assert "{slot}" not in json.dumps(loaded)
    assert not any("{slot}" in row["text"] for row in bound.rows)
    monkeypatch.chdir(main)
    manager = doctor.Report()
    doctor.check_registry(manager, "codex")
    assert not manager.failed
    assert sum("{slot}" in row["text"] for row in manager.rows) <= 1


def test_doctor_registry_fallback_is_shared_when_adapters_dir_is_unset(tmp_path, monkeypatch):
    from chef.guards.contracts import USER_CONFIG_ENV
    from chef.guards.registry_path import resolve_registry

    adapters, main = make_registry(tmp_path)
    stale = tmp_path / "stale-repo"
    (stale / "adapters").mkdir(parents=True)
    (stale / "adapters" / "projects.json").write_text(
        json.dumps([{"adapter": "t", "roots": [str(main)]}]), encoding="utf-8")
    home = tmp_path / "claude-home"
    home.mkdir()
    (home / "settings.json").write_text(json.dumps({
        "pluginConfigs": {"chef@chef": {"options": {"adapters_dir": str(adapters)}}}}), encoding="utf-8")
    monkeypatch.chdir(main)
    monkeypatch.delenv("HAN_ADAPTERS_DIR", raising=False)
    monkeypatch.delenv(USER_CONFIG_ENV, raising=False)
    monkeypatch.setenv("HAN_REPO", str(stale))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    paths = {runtime: resolve_registry(runtime, project=str(main)).path for runtime in ("claude", "codex", "grok")}
    assert len(set(paths.values())) == 1 and os.path.samefile(next(iter(paths.values())), adapters)
    for runtime in ("claude", "grok"):
        report = doctor.Report()
        doctor.check_registry(report, runtime)
        assert not report.failed
        assert any(row["area"] == "adapter" and row["level"] == "OK" for row in report.rows)
