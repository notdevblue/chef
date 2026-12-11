"""Fake native assignments are visible to common maintenance without model calls."""

import json
import hashlib
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from chef.guards import mission
from chef.health import service
from chef.infrastructure import cli_containment, cli_process
from chef.runtimes.hermes import native
from chef.workers import admission

@pytest.fixture
def assignment(tmp_path, monkeypatch):
    root = tmp_path / "native workspace"
    state = root / "state"
    (state / "sample").mkdir(parents=True)
    (state / "ACTIVE").write_text(json.dumps({"id": "sample", "session": "example-owner", "runtime": "hermes"}),
                                  encoding="utf-8")
    (state / "sample/mission.md").write_text("# Example task\n", encoding="utf-8")
    host = native.NativeWorkers(SimpleNamespace())
    monkeypatch.setattr(host, "check_tool_execution", lambda: None)
    return SimpleNamespace(root=root, state=state, active=mission.read_active(str(state)), host=host)

def enter(value):
    return value.host.assignment("researcher", str(value.root), str(value.state), value.active, None, None, settings={})

def test_revoked_and_drained_native_failure_does_not_leave_a_false_activity_fence(assignment):
    with pytest.raises(ValueError, match="example task failure"):
        with enter(assignment):
            assert service.busy(assignment.root)
            raise ValueError("example task failure")
    assert not service.busy(assignment.root)

def test_unconfirmed_native_process_cleanup_keeps_the_activity_fenced(assignment, monkeypatch):
    def revoke(job):
        job.revoked.set()
        raise cli_process.CleanupUncertain("example cleanup failure", {"pid": 123, "platform": "posix", "pgid": 123})

    monkeypatch.setattr(native.NativeJob, "revoke", revoke)
    with pytest.raises(cli_process.CleanupUncertain):
        with enter(assignment):
            pass
    assert service.busy(assignment.root)
    assert next(iter(admission._activities(assignment.root)["activities"].values()))["status"] == "uncertain"

def test_native_stop_without_owned_invocation_cannot_claim_cleanup():
    process = SimpleNamespace(pid=123, wait=lambda **kwargs: pytest.fail("unregistered process must not be reaped as proven cleanup"))
    with pytest.raises(cli_process.CleanupUncertain, match="owned invocation is unavailable"):
        native.NativeJob.stop_process(process)

def test_native_guard_passes_only_its_frozen_external_sources(assignment, tmp_path, monkeypatch):
    approved = (tmp_path / "approved-guide.md").resolve()
    approved.write_text("Approved example reference.\n", encoding="utf-8")
    fingerprint = hashlib.sha256(approved.read_bytes()).hexdigest()
    source_map = {str(approved): fingerprint}
    job = native.NativeJob(str(assignment.root), str(assignment.state), assignment.active,
                           None, None, "researcher", settings={"readOnlySources": source_map})
    unregistered = (tmp_path / "unregistered-guide.md").resolve()
    unregistered.write_text("Unregistered example reference.\n", encoding="utf-8")
    source_map[str(unregistered)] = hashlib.sha256(unregistered.read_bytes()).hexdigest()
    captured = []
    monkeypatch.setattr(native.workers, "worker_denial", lambda payload: captured.append(payload["han_hermes_worker"]) or "")
    monkeypatch.setattr(native.mission, "decide", lambda payload: SimpleNamespace(deny="", messages=[]))
    monkeypatch.setattr(native.workers, "project_denial", lambda *args, **kwargs: "")
    monkeypatch.setattr(native, "child_env", lambda *args: {})
    job.guard(native.READ, {"operation": "read", "path": str(approved)}, "example-task")
    assert captured[0]["readOnlySources"] == {str(approved): fingerprint}
    assert str(unregistered) not in captured[0]["readOnlySources"]
    captured[0]["readOnlySources"][str(approved)] = "0" * 64
    assert job.sources.files[str(approved)] == fingerprint

def native_lifecycle(assignment, monkeypatch):
    class Lifecycle:
        cancelled = 0
        cancel_error = None

        def launch(self, request):
            assignment.host.started(parent_session_id=assignment.active.session, child_session_id="example-child",
                                    child_subagent_id="example-handle", child_goal=request["goal"])
            return {"subagent_id": "example-handle", "role": "leaf"}

        def wait(self, handle, timeout_seconds):
            return {"completed": False}

        def cancel(self, handle, reason):
            self.cancelled += 1
            if self.cancel_error is not None:
                raise self.cancel_error

    lifecycle = Lifecycle()
    assignment.host.lifecycle = lifecycle
    monkeypatch.setattr(assignment.host, "check_available", lambda: None)
    return lifecycle

@pytest.mark.parametrize("failure", ["revoke", "all"])
def test_native_cleanup_attempts_every_stage_and_keeps_the_first_failure(assignment, monkeypatch, failure):
    lifecycle = native_lifecycle(assignment, monkeypatch)
    uncertainty = cli_process.CleanupUncertain("initial cleanup uncertainty", {"pid": 123, "platform": "posix", "pgid": 123})
    cancel_error, drain_error = RuntimeError("cancel was not confirmed"), RuntimeError("drain was not confirmed")
    if failure in ("cancel", "all"):
        lifecycle.cancel_error = cancel_error
    calls = {"revoke": 0, "drain": 0}
    original_revoke, original_drain = native.NativeJob.revoke, native.NativeJob.drain

    def revoke(job):
        calls["revoke"] += 1
        job.revoked.set()
        if calls["revoke"] == 1 and failure in ("revoke", "all"):
            raise uncertainty
        original_revoke(job)

    def drain(job):
        calls["drain"] += 1
        if calls["drain"] == 1 and failure in ("drain", "all"):
            raise drain_error
        original_drain(job)

    monkeypatch.setattr(native.NativeJob, "revoke", revoke)
    monkeypatch.setattr(native.NativeJob, "drain", drain)
    expected = uncertainty if failure in ("revoke", "all") else cancel_error if failure == "cancel" else drain_error
    with pytest.raises(type(expected)) as caught:
        assignment.host.run("researcher", "Inspect the example task.", 10, str(assignment.root), str(assignment.state),
                            assignment.active, None, None, settings={})
    assert caught.value is expected
    assert lifecycle.cancelled == 1
    assert calls == {"revoke": 2, "drain": 2}
    assert not assignment.host.pending and not assignment.host.children
    assert "example-child" in assignment.host.retired
    assert service.busy(assignment.root), "a later successful cleanup cannot erase the first unconfirmed stage"
    assert next(iter(admission._activities(assignment.root)["activities"].values()))["status"] == "uncertain"

def fake_native_spawn(monkeypatch, *, commit_error=None):
    events = []
    container = SimpleNamespace(reference=lambda: {"directory": "/example/invocation", "token": "example", "run": "example"},
        begin_close=lambda: events.append("close") or [{"state": "running", "pid": 123, "pgid": 123}],
        complete=lambda: events.append("complete"), discard=lambda: events.append("discard"))

    def commit(pid):
        events.append(("commit", pid))
        if commit_error is not None:
            raise commit_error

    @contextmanager
    def spawning(environment):
        events.append("intent")
        yield container, {**environment, "example-invocation": "bound"}, commit, lambda: events.append("abort")

    monkeypatch.setattr(cli_containment, "spawning", spawning)
    return container, events

