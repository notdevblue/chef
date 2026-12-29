import json
import os
from pathlib import Path

import pytest

from chef.workers import context, controller, identity
from chef.workers.store import Store


@pytest.fixture
def live(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    (root / "brief.json").write_text("{}", encoding="utf-8")
    home = (tmp_path / "worker-home").resolve()
    key, token = "a" * 64, "b" * 32
    context_path = tmp_path / "context.json"
    owner = {"runtime": "claude", "session": "owner", "mission": "mission", "unit": "unit",
             "state": str(root / "state"), "files": ["feature.txt"],
             "lease": {"key": key, "token": token, "store": str(home)}}
    data = {"owner": owner, "backend": "codex", "phase": "work", "role": "dev-small", "pid": 42,
            "cwd": str(root), "contextPath": str(context_path), "digest": "impl",
            "cancelPath": str(home / "attempts" / key / token / "cancel.json")}
    request = {"ownerRuntime": "claude", "ownerSession": "owner", "mission": "mission", "unit": "unit",
               "project": str(root), "role": "dev-small", "actualRole": "dev-small", "inputDigest": "input",
               "files": ["feature.txt"], "implementation": "impl", "adapterDigest": controller.digest({}),
               "before": {"brief.json": "c" * 64}, "inputKinds": {"brief.json": "file"}}
    record = {"key": key, "token": token, "status": "running", "pid": 42, "route": {"runtime": "codex"},
              "request": request}
    monkeypatch.setattr(context, "read", lambda: data)
    monkeypatch.setattr(identity, "process_owner_alive", lambda row: True)
    monkeypatch.setattr("chef.workers.admission.known_stores", lambda project: {Path(os.path.normcase(home)): True})
    monkeypatch.setattr(Store, "inspect_records", lambda self, **kwargs: [record] if kwargs.get("key") == key else [])
    monkeypatch.setattr(controller, "ownership", lambda request: ({}, owner))
    Path(data["cancelPath"]).parent.mkdir(parents=True)
    identity.bind_context(data)
    identity.remember_session(data, "actual-child")
    payload = {"tool_name": "Write", "session_id": "owner", "agent_id": identity.attempt_actor(data),
               "cwd": str(root), "chef_worker_session": "actual-child"}
    return data, record, payload


def test_verified_owner_and_worker_are_distinct(live):
    from chef.guards import mission
    from chef.infrastructure.fingerprints import execution_digest
    from chef.workers import edits

    data, record, payload = live
    result = identity.from_hook({**payload, "ownerRuntime": "grok", "runtime": "claude",
                                 "files": ["spoofed.txt"]}, runtime="codex")
    assert result["ownerRuntime"] == "claude"
    assert result["runtime"] == "codex"
    assert result["workerSession"] == "actual-child"
    assert result["inputs"] == {"brief.json": "c" * 64}
    assert result["files"] == ["feature.txt"]
    assert data["owner"]["lease"]["token"] not in str(result)
    root = Path(data["cwd"])
    adapter = root / ".claude" / "orchestrator"
    adapter.mkdir(parents=True)
    (adapter / "adapter.json").write_text(json.dumps({
        "schema": 1, "paths": {"stateDir": "state"}, "guard": {"coordinatorWrite": ["state/**"]},
    }), encoding="utf-8")
    state = Path(data["owner"]["state"])
    state.mkdir(parents=True, exist_ok=True)
    (state / "ACTIVE").write_text(json.dumps({"id": "mission", "session": "owner"}), encoding="utf-8")
    (root / "feature.txt").write_text("one\n", encoding="utf-8")
    Path(data["contextPath"]).write_text("{}", encoding="utf-8")
    digest = execution_digest()
    data["digest"] = record["request"]["implementation"] = digest
    with pytest.raises(ValueError):
        identity.applied_edit(data)
    data["pid"] = record["pid"] = os.getpid()
    target = root / "feature.txt"
    for runtime in ("grok", "claude", "codex"):
        data["owner"]["runtime"] = record["request"]["ownerRuntime"] = runtime
        edits.authorize(data, root, target, "two\n")
    forged = {**data, "pid": 42}
    record["pid"] = 42
    denied = mission.decide({
        "cwd": str(root), "session_id": "owner", "han_runtime": "grok", "tool_name": "Write",
        "tool_input": {"file_path": str(target)}, "han_worker": forged,
        "chef_supervisor_edit": {"backend": "codex", "jobKey": data["owner"]["lease"]["key"],
                                 "role": "dev-small", "unit": "unit"},
    })
    assert denied.deny
    record["pid"] = data["pid"]
    direct = mission.decide({
        "cwd": str(root), "session_id": "owner", "han_runtime": "grok", "tool_name": "Write",
        "tool_input": {"file_path": str(target)},
    })
    assert direct.deny
    native = mission.decide({
        "cwd": str(root), "session_id": "owner", "han_runtime": "grok", "subagentType": "dev-small",
        "tool_name": "Write", "tool_input": {"file_path": str(target)},
    })
    assert not native.deny
    with pytest.raises(ValueError):
        edits.authorize(data, root, root / "other.txt", "x\n")
    data["role"] = record["request"]["role"] = "researcher"
    with pytest.raises(ValueError):
        edits.authorize(data, root, target, "two\n")
    snapshot = Path(data["owner"]["lease"]["store"]) / "attempts" / data["owner"]["lease"]["key"] / data["owner"]["lease"]["token"] / "adapter.json"
    snapshot.write_text("{}", encoding="utf-8")
    identity.from_hook({**payload, "tool_name": "Read", "tool_input": {"file_path": str(root / "brief.json")}})


@pytest.mark.parametrize("field,value", [("session_id", "other")])
def test_altered_hook_identity_is_denied(live, field, value):
    _, _, payload = live
    with pytest.raises(ValueError):
        identity.from_hook({**payload, field: value})


def test_revoked_or_replaced_reservation_has_no_authority(live):
    data, record, payload = live
    record["status"] = "completed"
    with pytest.raises(ValueError, match="reservation expired"):
        identity.from_hook(payload)
    record["status"] = "running"
    with pytest.raises(ValueError, match="session changed"):
        identity.remember_session(data, "new-child")
    data["owner"]["files"] = ["forged.txt"]
    with pytest.raises(ValueError, match="scope differs"):
        identity.from_hook(payload)


def test_frozen_brief_cannot_disappear_from_project_authority(live):
    data, _, payload = live
    Path(data["cwd"], "brief.json").unlink()
    assert identity.from_hook(payload)["inputs"] == {"brief.json": "c" * 64}


def test_native_startup_requires_the_running_reservation_before_recording(live):
    data, record, _ = live
    marker = Path(data["contextPath"]).parent / identity.SESSION_FILE
    marker.unlink()
    start = {"hook_event_name": "SessionStart", "session_id": "native-worker", "cwd": data["cwd"]}
    record["status"] = "completed"
    with pytest.raises(ValueError, match="reservation expired"):
        context.normalize(start, "codex")
    assert not marker.exists()
    record["status"] = "running"
    assert context.normalize(start, "codex")["chef_worker_session"] == "native-worker"
    with pytest.raises(ValueError, match="session changed"):
        context.normalize({**start, "session_id": "different-worker"}, "codex")
    assert identity.observed_session(data) == "native-worker"


def test_worker_cannot_issue_a_supervisor_phase(live, monkeypatch):
    _, _, payload = live
    monkeypatch.setattr(identity.os, "getppid", lambda: 41)
    args = {**payload, "tool_name": "ChefWorkerPrepare", "tool_input": {}}
    with pytest.raises(ValueError, match="directly from the worker supervisor"):
        identity.from_hook(args)
    monkeypatch.setattr(identity.os, "getppid", lambda: 42)
    assert identity.from_hook(args)["supervisorOperation"] == "ChefWorkerPrepare"


def test_sandboxed_session_start_reads_a_read_only_worker_store(tmp_path, monkeypatch):
    root = (tmp_path / "project").resolve()
    root.mkdir()
    (root / "feature.txt").write_text("one\n", encoding="utf-8")
    home = (tmp_path / "worker-home").resolve()
    request = {"project": str(root), "ownerRuntime": "claude", "ownerSession": "owner",
               "mission": "mission", "unit": "unit", "role": "dev-small", "inputDigest": "input",
               "files": ["feature.txt"], "implementation": "impl", "adapterDigest": controller.digest({})}
    store = Store(home)
    job = store.reserve(request, [{"runtime": "grok", "available": True, "roles": ["dev-small"], "tools": []}])
    store.start(job["key"], job["token"], os.getpid())
    owner = {"runtime": "claude", "session": "owner", "mission": "mission", "unit": "unit",
             "state": str(root / "state"), "files": ["feature.txt"],
             "lease": {"key": job["key"], "token": job["token"], "store": str(home)}}
    data = {"owner": owner, "backend": "grok", "phase": "work", "role": "dev-small", "pid": os.getpid(),
            "cwd": str(root), "contextPath": str(tmp_path / "context.json"), "digest": "impl",
            "expectedSession": "launched-session",
            "cancelPath": str(home / "attempts" / job["key"] / job["token"] / "cancel.json")}
    Path(data["cancelPath"]).parent.mkdir(parents=True)
    identity.bind_context(data)
    monkeypatch.setattr(context, "read", lambda: data)
    monkeypatch.setattr(controller, "ownership", lambda request: ({}, owner))
    home.chmod(0o555)
    try:
        recorded = context.normalize({"hook_event_name": "SessionStart", "session_id": "launched-session",
                                      "cwd": str(root)}, "grok")
        marker = Path(data["contextPath"]).parent / identity.SESSION_FILE
        assert recorded["chef_worker_session"] == "launched-session"
        assert marker.is_file() and identity.observed_session(data) == "launched-session"
    finally:
        home.chmod(0o700)


def test_worker_cannot_point_at_a_copy_of_the_registered_hook_context(tmp_path, monkeypatch):
    original = tmp_path / "context.json"
    copy = tmp_path / "copied.json"
    copy.write_text(json.dumps({"owner": {"lease": {"key": "lease"}}, "contextPath": str(original)}),
                    encoding="utf-8")
    monkeypatch.setenv(context.ENV, str(copy))
    with pytest.raises(ValueError, match="different file than the live registration"):
        context.read()
