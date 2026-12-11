"""Doctor checks role routes and the shared config without dispatch."""
import hashlib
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

