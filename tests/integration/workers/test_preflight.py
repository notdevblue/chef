"""Effective routing, optional backends and host observation without external services."""

import json
from pathlib import Path

import pytest

from chef.cli import doctor
from chef.infrastructure import user_config
from chef.workers import backends, controller, policy, preflight

def make_environment(tmp_path, monkeypatch):
    config = tmp_path / "home/config.json"
    config.parent.mkdir()
    monkeypatch.setattr(user_config, "path", lambda: config)
    monkeypatch.delenv("CHEF_WORKERS_MODE", raising=False)
    monkeypatch.setattr(backends, "auth", lambda *_: pytest.fail("static checks must not authenticate"))
    return config

@pytest.fixture
def environment(tmp_path, monkeypatch):
    return make_environment(tmp_path, monkeypatch)

def configure(path, workers):
    path.write_text(json.dumps({"workers": workers}), encoding="utf-8")

def role_file(tmp_path, runtime):
    path = tmp_path / (runtime + (".toml" if runtime == "codex" else ".md"))
    path.write_text('developer_instructions = "Inspect assigned inputs."\n' if runtime == "codex"
                    else '---\nmodel: inherit\neffort: high\n---\nInspect assigned inputs.\n', encoding="utf-8")
    return str(path)

def inspect(adapter, runtime):
    report = doctor.Report()
    doctor.check_worker_roles(report, "plain", adapter, [], runtime)
    return report

from tests.support import scenario

def test_backend_preflight_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_single_service_never_requires_other_host_definitions', [{'owner': owner, 'target': target} for owner in ['claude', 'codex', 'grok'] for target in ['claude', 'codex', 'grok']]),
        ('test_global_role_route_controls_required_definitions', [{'owner': owner, 'target': target} for owner in ['claude', 'codex', 'grok'] for target in ['claude', 'codex', 'grok']]),
        ('test_profile_selection_controls_required_service', [{'target': target} for target in ['claude', 'codex', 'grok']]),
        ('test_disabled_service_and_disallowed_roles_are_not_required', [{}]),
        ('test_auto_candidate_failure_warns_when_an_allowed_definition_remains', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('backend_preflight_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    environment = make_environment(tmp_path, monkeypatch)
                    if case_id == 'test_single_service_never_requires_other_host_definitions':
                        owner = values['owner']
                        target = values['target']
                        configure(environment, {"mode": target, "runtimes": [target]})
                        adapter = {"roles": {"research": "project-reader"},
                                   "workers": {"roleDefinitions": {target: {"project-reader": role_file(tmp_path, target)}}}}
                        report = inspect(adapter, owner)
                        assert not report.failed
                        assert not any(row["level"] == "WARN" for row in report.rows)
                    if case_id == 'test_global_role_route_controls_required_definitions':
                        owner = values['owner']
                        target = values['target']
                        configure(environment, {"roleRouting": {"code-reviewer": {"runtime": target}}})
                        adapter = {"roles": {"review": "project-auditor"}, "workers": {
                            "roleDefinitions": {target: {"project-auditor": role_file(tmp_path, target)}}}}
                        report = inspect(adapter, owner)
                        assert not report.failed
                        assert not any(row["level"] == "WARN" for row in report.rows)
                    if case_id == 'test_profile_selection_controls_required_service':
                        target = values['target']
                        configure(environment, {"profiles": {"selected": {"runtime": target}}, "allowedProfiles": ["selected"]})
                        adapter = {"roles": {"research": "project-reader"}, "workers": {
                            "roleDefinitions": {target: {"project-reader": role_file(tmp_path, target)}}}}
                        report = inspect(adapter, "codex")
                        assert not report.failed
                        assert not any(row["level"] == "WARN" for row in report.rows)
                    if case_id == 'test_disabled_service_and_disallowed_roles_are_not_required':
                        configure(environment, {"mode": "codex", "runtimes": ["codex"]})
                        adapter = {"roles": {"review": "unused-auditor"}, "agents": {"allow": ["chef:researcher"]},
                                   "workers": {"roleDefinitions": {"grok": {"spare-reader": str(tmp_path / "missing.md")}}}}
                        report = inspect(adapter, "claude")
                        assert not report.failed
                        assert any("not selected" in row["text"] for row in report.rows)
                    if case_id == 'test_auto_candidate_failure_warns_when_an_allowed_definition_remains':
                        configure(environment, {"runtimes": ["claude", "codex"]})
                        adapter = {"roles": {"research": "project-reader"}, "workers": {
                            "roleDefinitions": {"claude": {"project-reader": role_file(tmp_path, "claude")}}}}
                        report = inspect(adapter, "codex")
                        assert not report.failed
                        assert any(row["level"] == "WARN" and "codex" in row["text"] for row in report.rows)

