import os

import json

import subprocess

import sys

from pathlib import Path

from types import SimpleNamespace

import pytest

from chef.workers import process

@pytest.mark.skipif(os.name != "nt", reason="Windows job-object completion contract")
def test_cleanup_confirmation_failure_returns_owned_uncertainty_instead_of_timeout(tmp_path, monkeypatch):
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

def test_persisted_unknown_or_windows_pid_lists_cannot_claim_cleanup_confirmation():
    assert process.cleanup_confirmed(None) is False
    assert process.cleanup_confirmed({"platform": "nt", "pid": 123, "ownedPids": []}) is False
    assert process.cleanup_confirmed({"platform": "posix", "pgid": True}) is False

def test_posix_cleanup_confirmation_only_observes_group_liveness(monkeypatch):
    calls = []

    def absent(group, signal):
        calls.append((group, signal))
        raise ProcessLookupError()

    monkeypatch.setattr(process, "os", SimpleNamespace(name="posix", killpg=absent))
    assert process.cleanup_confirmed({"platform": "posix", "pgid": 456}) is True
    assert calls == [(456, 0)]

def test_darwin_eperm_probe_defers_to_member_scan_and_zombie_only_group_is_terminated(monkeypatch):
    from chef.infrastructure import cli_containment

    def eperm(group, signal):
        raise PermissionError()

    members = []
    monkeypatch.setattr(process, "os", SimpleNamespace(name="posix", killpg=eperm))
    monkeypatch.setattr(process, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(cli_containment, "os", SimpleNamespace(killpg=eperm))
    monkeypatch.setattr(cli_containment, "_darwin_sysctl_processes", lambda selector, group: list(members))
    members[:] = [{"pid": 10, "status": 5, "group": 456}, {"pid": 11, "status": 5, "group": 456}]
    assert process.cleanup_confirmed({"platform": "posix", "pgid": 456}) is True
    members.append({"pid": 12, "status": 2, "group": 456})
    assert process.cleanup_confirmed({"platform": "posix", "pgid": 456}) is False
    members[:] = [{"pid": 10, "status": 5, "group": 999}]  # foreign membership is never proof
    assert process.cleanup_confirmed({"platform": "posix", "pgid": 456}) is False
    members.clear()  # no members but EPERM still is not proof of absence
    assert process.cleanup_confirmed({"platform": "posix", "pgid": 456}) is False

