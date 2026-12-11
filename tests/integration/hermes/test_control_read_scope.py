"""Hermes worker queries share the explicit owner and frozen reference scope."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from chef.guards import mission
from chef.infrastructure import user_config
from chef.runtimes.hermes import claude, native, workers
from chef.workers import verification

def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def make_workspace(tmp_path, monkeypatch):
    root = tmp_path / "sample-workspace"
    folder = root / "state/sample-mission"
    folder.mkdir(parents=True)
    (folder / "mission.md").write_text("# Sample mission\n", encoding="utf-8")
    state = root / "state"
    (state / "ACTIVE").write_text(json.dumps({"id": "sample-mission", "session": "sample-parent", "runtime": "hermes"}),
                                   encoding="utf-8")
    guide = tmp_path.resolve() / "registered-input.json"
    guide.write_text("{}", encoding="utf-8")
    other = tmp_path.resolve() / "unregistered-input.json"
    other.write_text("{}", encoding="utf-8")
    for name in ("HAN_ADAPTERS_DIR", "HAN_REPO", "CLAUDE_PROJECT_DIR", workers.WORKER_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "profile"))
    monkeypatch.setenv("CHEF_WORKERS_HOME", str(tmp_path / "workers"))
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "chef-config/config.json")
    data = {"cwd": str(root.resolve()), "state": str(state.resolve()), "session": "sample-parent",
            "mission": "sample-mission", "role": "researcher", "guard": None,
            "readOnlySources": {str(guide): fingerprint(guide)}}
    return SimpleNamespace(root=root, state=state, guide=guide, other=other, data=data,
                           active=mission.read_active(str(state)), home=tmp_path / "worker-calls")

@pytest.fixture
def workspace(tmp_path, monkeypatch):
    return make_workspace(tmp_path, monkeypatch)

def query(workspace, arguments, *, legacy=False, project=None, include_project=True):
    script = verification.LEGACY if legacy else verification.UNIFIED
    if include_project:
        selector = f'--project "{workspace.data["cwd"] if project is None else project}"'
        arguments = selector + " " + arguments if legacy else arguments + " " + selector
    return f'"{sys.executable}" "{script}" ' + arguments

def payload(workspace, command, *, data=None, inputs=None):
    return {"han_runtime": "hermes", "cwd": str(workspace.root), "han_hermes_worker": data or workspace.data,
            "tool_name": "Bash", "tool_input": {"command": command, **(inputs or {})}}

from tests.support import scenario

def test_hermes_owner_query_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_owned_mission_query_uses_the_hermes_parent_context', [{'legacy': legacy} for legacy in [False, True]]),
        ('test_query_cannot_change_owner_or_mutate_mission_state', [{'arguments': arguments} for arguments in ['mission context --runtime hermes --mission another-mission', 'mission context --runtime codex --mission sample-mission', 'mission context --runtime hermes', 'mission context --mission sample-mission', 'complete M1 --runtime hermes --mission sample-mission', 'review-scope M1 --runtime hermes --mission sample-mission']]),
        ('test_query_cannot_select_another_project_or_working_directory', [{}]),
        ('test_owner_query_requires_the_explicit_absolute_project', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('hermes_owner_query_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    workspace = make_workspace(tmp_path, monkeypatch)
                    if case_id == 'test_owned_mission_query_uses_the_hermes_parent_context':
                        legacy = values['legacy']
                        arguments = ("--runtime hermes --mission sample-mission context" if legacy
                                     else "mission context --runtime hermes --mission sample-mission")
                        assert workers.worker_denial(payload(workspace, query(workspace, arguments, legacy=legacy))) == ""
                    if case_id == 'test_query_cannot_change_owner_or_mutate_mission_state':
                        arguments = values['arguments']
                        before = workers.protected_state(str(workspace.state), workspace.active.id)
                        assert workers.worker_denial(payload(workspace, query(workspace, arguments)))
                        assert workers.protected_state(str(workspace.state), workspace.active.id) == before
                    if case_id == 'test_query_cannot_select_another_project_or_working_directory':
                        base = "mission context --runtime hermes --mission sample-mission"
                        assert workers.worker_denial(payload(workspace, query(workspace, base, project=workspace.root.parent)))
                        assert workers.worker_denial(payload(workspace, query(workspace, base), inputs={"cwd": str(workspace.root.parent)}))
                    if case_id == 'test_owner_query_requires_the_explicit_absolute_project':
                        base = "mission context --runtime hermes --mission sample-mission"
                        assert workers.worker_denial(payload(workspace, query(workspace, base, include_project=False)))
                        assert workers.worker_denial(payload(workspace, query(workspace, base, project=".")))

