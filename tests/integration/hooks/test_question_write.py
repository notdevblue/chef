"""Question files stay protected from direct tool writes."""
import json

import pytest
from chef.guards import mission as mission_guard
from chef.guards import questions as question_write_guard

from tests.support import isolate

@pytest.fixture
def project(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(mission_guard.execution, "registry_directory", lambda: tmp_path / "execution-registry")
    root = tmp_path / "sample-project"
    adapter = root / ".claude/orchestrator"
    adapter.mkdir(parents=True)
    (adapter / "adapter.json").write_text(json.dumps({
        "schema": 1, "paths": {"stateDir": "state"}, "guard": {"coordinatorWrite": ["state/**"]},
    }), encoding="utf-8")
    state = root / "state"
    state.mkdir()
    (state / "ACTIVE").write_text('{"id":"mission","session":"owner"}', encoding="utf-8")
    return root

def decide(project, tool, key, target, session="owner", runtime="claude"):
    return mission_guard.decide({
        "cwd": str(project), "session_id": session, "han_runtime": runtime,
        "tool_name": tool, "tool_input": {key: target},
    })

def test_question_paths_are_denied_for_each_write_tool(project):
    tools = [("Write", "file_path"), ("Edit", "path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path")]
    targets = [
        "state/mission/ask-1.md",
        "state/mission/confirm-A.md",
        "state/mission/questions/ask-1.json",
        "state/mission/questions/history/ask-1/r1.json",
    ]
    for tool, key in tools:
        for target in targets:
            assert decide(project, tool, key, target).deny, (tool, target)
            path = project / target
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("old", encoding="utf-8")
            assert decide(project, tool, key, target).deny, (tool, target)
    (project / "state/mission/questions").mkdir(parents=True, exist_ok=True)
    (project / "state/mission/ask-1.md").write_text("q", encoding="utf-8")
    payload = {"cwd": str(project), "session_id": "owner", "han_runtime": "claude"}
    contexts = question_write_guard.mission_contexts(payload, [], mission_guard)
    assert question_write_guard.protected_tree(str(project / "state/mission"), str(project), contexts, mission_guard)

def test_ordinary_source_read_is_allowed(project):
    result = mission_guard.decide({
        "cwd": str(project), "session_id": "owner", "han_runtime": "claude",
        "tool_name": "Read", "tool_input": {"file_path": "src/app.py"},
    })
    assert not result.deny
