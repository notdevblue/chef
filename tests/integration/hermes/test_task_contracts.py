"""Native task policy uses invented unit scopes and explicit role aliases."""

import hashlib
import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from chef.guards import adapters, mission
from chef.infrastructure import user_config
from chef.mission.contracts import UNIT_HEADER
from chef.runtimes.hermes import contracts, native, plugin, workers

def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")

def make_project(tmp_path, monkeypatch):
    root = tmp_path / "sample workspace"
    root.mkdir()
    folder = root / "state/sample-mission"
    folder.mkdir(parents=True)
    (folder / "mission.md").write_text("# Invented task\n", encoding="utf-8")
    write_json(root / "state/ACTIVE", {"id": "sample-mission", "session": "sample-owner", "runtime": "hermes"})
    guide = tmp_path.resolve() / "approved-guide.md"
    guide.write_text("Selected external reference.", encoding="utf-8")
    definition = root / ".codex/agents/package-builder.toml"
    definition.parent.mkdir(parents=True)
    definition.write_text('developer_instructions = "Use only the selected package contract."\n', encoding="utf-8")
    descriptor = {"path": ".codex/agents/package-builder.toml", "sha256": fingerprint(definition), "modelPolicy": "inherit"}
    adapter = {
        "schema": 1, "paths": {"stateDir": "state"}, "agents": {"allow": ["chef:*"]},
        "roles": {"implementSmall": "chef:dev-small", "research": "chef:researcher"},
        "workers": {"backend": "hermes", "roleContracts": {"dev-small": descriptor, "package-builder": descriptor},
                    "hermesRoles": {"dev-small": {"model": "sample-model", "provider": "sample-provider"}}},
        "taskContracts": {
            "package": {"allowedPaths": ["packages/**"], "excludedPaths": ["packages/cache/**"],
                        "roles": {"implementSmall": "package-builder"},
                        "readOnlySources": {str(guide): fingerprint(guide)}},
            "workspace": {"allowedPaths": ["notes/**"], "roles": {"implementSmall": "chef:dev-small"}},
        },
    }
    selected = root / ".hermes/orchestrator/adapter.json"
    write_json(selected, adapter)
    for name in ("HAN_ADAPTERS_DIR", "HAN_REPO", "CLAUDE_PROJECT_DIR", workers.WORKER_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "chef-config/config.json")
    monkeypatch.setattr(adapters, "in_place_adapters_dir", lambda: str(tmp_path / "missing"))

    def unit(files):
        row = {key: "-" for key in UNIT_HEADER}
        row.update(id="M1", files=json.dumps(files), timebox="10", status="doing")
        (folder / "units.tsv").write_text("\t".join(UNIT_HEADER) + "\n" + "\t".join(row[key] for key in UNIT_HEADER) + "\n",
                                          encoding="utf-8")

    unit(["packages/main.py"])
    return SimpleNamespace(root=root, folder=folder, selected=selected, adapter=adapter,
                           guide=guide, definition=definition, descriptor=descriptor, unit=unit)

@pytest.fixture
def project(tmp_path, monkeypatch):
    return make_project(tmp_path, monkeypatch)

class CaptureNative:
    def __init__(self):
        self.calls = []

    def run(self, role, prompt, timeout, cwd, state, active, checker, slot, config=None, settings=None):
        self.calls.append({"role": role, "settings": settings, "config": config})
        routing, body = contracts.role_contract(settings or {}, cwd, role, config)
        return {"ok": True, "routing": routing, "body": body}

def delegate(project, capture, **arguments):
    return workers.delegate({"role": "chef:dev-small", "prompt": "Implement the selected unit.", "unit": "M1", **arguments},
                            session_id="sample-owner", cwd=str(project.root), native=capture)

from tests.support import scenario

def test_hermes_task_policy_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_native_unit_selects_alias_body_references_and_preserves_routing', [{}]),
        ('test_workspace_default_does_not_inherit_legacy_logical_role_body', [{'default_role': default_role} for default_role in ['chef:dev-small', 'dev-small']]),
        ('test_requested_scope_cannot_replace_the_trusted_unit_domain', [{'arguments': arguments} for arguments in [{'files': ['notes/review.md']}, {'taskKind': 'workspace', 'files': ['notes/review.md']}, {'files': ['packages/cache/generated.py']}]]),
        ('test_native_structured_files_must_be_a_subset_of_the_approved_unit', [{'arguments': arguments} for arguments in [{'files': ['packages/other.py']}, {'files': ['packages/other.py'], 'taskKind': 'package'}]]),
        ('test_unresolved_unit_scope_cannot_be_replaced_by_explicit_task_files', [{'scope': scope} for scope in [[], 'Inspect package files', ['../outside.py'], ['packages/main.py', 4]]]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('hermes_task_policy_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    project = make_project(tmp_path, monkeypatch)
                    if case_id == 'test_native_unit_selects_alias_body_references_and_preserves_routing':
                        capture = CaptureNative()
                        result = delegate(project, capture)
                        assert result["body"] == "Use only the selected package contract."
                        assert result["routing"] == {"model": "sample-model", "provider": "sample-provider"}
                        settings = capture.calls[0]["settings"]
                        assert settings["roleContracts"] == {"dev-small": project.descriptor}
                        assert settings["readOnlySources"] == {str(project.guide): fingerprint(project.guide)}
                        assert settings["taskContract"]["allowedPaths"] == ["packages/**"]
                        assert "units.tsv" in " ".join(settings["missionSnapshot"])
                    if case_id == 'test_workspace_default_does_not_inherit_legacy_logical_role_body':
                        default_role = values['default_role']
                        project.unit(["notes/review.md"])
                        project.adapter["taskContracts"]["workspace"]["roles"]["implementSmall"] = default_role
                        write_json(project.selected, project.adapter)
                        capture = CaptureNative()
                        result = delegate(project, capture)
                        assert result["body"] == ""
                        assert capture.calls[0]["settings"]["roleContracts"] == {}
                        assert "readOnlySources" not in capture.calls[0]["settings"]
                    if case_id == 'test_requested_scope_cannot_replace_the_trusted_unit_domain':
                        arguments = values['arguments']
                        capture = CaptureNative()
                        with pytest.raises(ValueError, match="outside|fit one"):
                            delegate(project, capture, **arguments)
                        assert capture.calls == []
                    if case_id == 'test_native_structured_files_must_be_a_subset_of_the_approved_unit':
                        arguments = values['arguments']
                        capture = CaptureNative()
                        with pytest.raises(ValueError, match="outside the approved unit scope"):
                            delegate(project, capture, **arguments)
                        assert capture.calls == []
                    if case_id == 'test_unresolved_unit_scope_cannot_be_replaced_by_explicit_task_files':
                        scope = values['scope']
                        project.unit(scope)
                        capture = CaptureNative()
                        with pytest.raises(ValueError, match="approved unit with an exact file scope"):
                            delegate(project, capture, files=["packages/main.py"], taskKind="package")
                        assert capture.calls == []

