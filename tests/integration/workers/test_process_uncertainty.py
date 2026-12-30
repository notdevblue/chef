import os

import json

import subprocess

import sys

import time

from pathlib import Path

from types import SimpleNamespace

import pytest

from chef.infrastructure import cli_process
from chef.infrastructure.fingerprints import execution_digest as implementation_digest
from chef.workers import controller, process
from chef.workers.snapshots import input_snapshot, snapshot

def test_persisted_unknown_or_windows_pid_lists_cannot_claim_cleanup_confirmation(tmp_path, monkeypatch):
    assert process.cleanup_confirmed(None) is False
    assert process.cleanup_confirmed({"platform": "nt", "pid": 123, "ownedPids": []}) is False
    assert process.cleanup_confirmed({"platform": "posix", "pgid": True}) is False
    if os.name != "nt":
        return
    terminate = process.WindowsJob.terminate

    def unconfirmed(job, timeout=5):
        terminate(job, timeout)
        raise OSError("synthetic confirmation failure")

    monkeypatch.setattr(process.WindowsJob, "terminate", unconfirmed)
    with pytest.raises(process.CleanupUncertain) as caught:
        process.run([sys.executable, "-c", "import time; time.sleep(30)"], "", cwd=tmp_path,
                    env=dict(os.environ), timeout=0.1)
    details = caught.value.details
    assert caught.value.reason == "process-cleanup-unconfirmed"
    assert details["pid"] > 0 and details["rootStart"] is not None
    assert details["ownedPids"] == [details["pid"]] and details["complete"] is False
    assert json.loads(json.dumps(details)) == details
    assert process.cleanup_confirmed(details) is False

def _throttle_store(tmp_path, monkeypatch):
    project, store_root, key, token = tmp_path / "proj", tmp_path / "store", "a" * 64, "b" * 32
    project.mkdir()
    (project / "in.txt").write_text("a")
    (project / "out.txt").write_text("b")
    directory = store_root / "attempts" / key / token
    directory.mkdir(parents=True)
    adapter = {"schema": 1}
    request = {"project": str(project), "role": "researcher", "prompt": "count fruit", "files": ["out.txt"],
               "inputPaths": ["in.txt"], "before": input_snapshot(str(project), ["in.txt"]),
               "beforeFiles": snapshot(str(project), ["out.txt"]), "adapterDigest": controller.digest(adapter),
               "implementation": implementation_digest(), "ownerRuntime": "claude", "ownerSession": "s",
               "mission": "m", "unit": "U1"}
    (directory / "request.json").write_text(json.dumps(request))
    record = {"key": key, "token": token, "status": "reserved", "request": request, "route": {"runtime": "codex"}}
    store = SimpleNamespace(root=store_root, get=lambda key, reconcile=False: dict(record), start=lambda *a: None,
                            finish=lambda key, token, result, status=None: {"status": "completed", "result": result},
                            note_model_success=lambda *a, **k: None)
    clock, owned, seen = [100.0], [], {}
    monkeypatch.setattr(controller.time, "monotonic", lambda: clock[0])

    def ownership(request, brief=False):
        owned.append(clock[0])
        if clock[0] >= 160:
            raise ValueError("lost")
        return adapter, {"runtime": "claude"}

    def run(*args, cancelled, **kwargs):
        seen["early"] = cancelled() is False and owned == [100.0]
        clock[0] = 129.9
        seen["before"] = cancelled() is False and owned == [100.0]
        clock[0] = 130.0
        seen["due"] = cancelled() is False and owned == [100.0, 130.0]
        clock[0] = 160.0
        seen["lost"] = cancelled() is True
        (directory / "cancel.json").write_text("{}")
        seen["cancel"] = cancelled() is True
        clock[0] = 100.0
        return {"ok": True, "result": "ok"}

    monkeypatch.setattr(controller, "ownership", ownership)
    monkeypatch.setattr(controller.backends, "run", run)
    return store, key, token, seen

def test_wait_cancel_and_ownership_throttle(tmp_path, monkeypatch):
    env, waits, wait_pid = dict(os.environ), [], cli_process.wait_pid
    monkeypatch.setattr(cli_process, "wait_pid", lambda pid, timeout=None: waits.append(timeout) or wait_pid(pid, timeout))
    assert cli_process.run([sys.executable, "-c", "pass"], "", cwd=tmp_path, env=env).returncode == 0 and waits
    started = time.monotonic()
    with pytest.raises(cli_process.Cancelled):
        cli_process.run([sys.executable, "-c", "import time; time.sleep(30)"], "", cwd=tmp_path, env=env,
                        cancelled=lambda: time.monotonic() - started >= 0.05)
    assert time.monotonic() - started < 2
    store, key, token, seen = _throttle_store(tmp_path, monkeypatch)
    controller.supervise(key, token, store=store)
    assert seen == {"early": True, "before": True, "due": True, "lost": True, "cancel": True}
