"""An operator can take over a mission without accepting interrupted work."""

import json
import os

import pytest

from chef.cli import mission_entry
from chef.guards import mission
from chef.health import service
from chef.mission import recovery, transitions
from chef.verification.execution import process_start
from tests.integration.workers.test_reservation_recovery import (
    CID, NEW, OLD, args_for, authorization, project, reserve, set_owner, stopped_pids,
)


def run(argv):
    return recovery.run(recovery.options(argv), argv)


def preview(job, *, runtime="codex", session=NEW):
    argv = args_for(job["key"], runtime=runtime, handoff=True, apply=False)
    return run([*argv, "--session", session])["jobs"][0]


@pytest.fixture
def undrained(project, stopped_pids):
    root, _ = project

    def make(runtime="codex", *, native=False):
        set_owner(root, OLD, runtime)
        store, job, directory = reserve(root, stopped_pids, native=native, owner_runtime=runtime)
        (directory / "execution-drain.json").write_text('{"schema":1,"status":"unconfirmed"}', encoding="utf-8")
        store.finish(job["key"], job["token"], {"ok": False, "error": "orchard tally was interrupted"},
                     status="needs-inspection")
        return root, store, job, directory

    return make


@pytest.mark.parametrize("runtime", ["claude", "codex", "grok"])
def test_explicit_override_preserves_work_and_unblocks_normal_resume(undrained, runtime, monkeypatch):
    root, store, job, _ = undrained(runtime)
    active = (root / "state/ACTIVE").read_bytes()
    registry = store.path.read_bytes()
    fruit = (root / "fruit.txt").read_bytes()
    pending = root / "state" / CID / "units.tsv"
    units = pending.read_bytes()
    monkeypatch.setattr(service, "run", lambda *a, **kw: {
        "status": "busy" if service._store_busy(root, store.root, required=True) else "healthy"})
    monkeypatch.setattr(service, "public", lambda state: state)
    assert mission_entry.enter(str(root), runtime, "resume", NEW, CID)["action"] == "needs-input"
    row = preview(job, runtime=runtime)
    assert not row["releasable"] and row["operatorOverride"]["toSession"] == NEW
    assert store.path.read_bytes() == registry
    argv = args_for(job["key"], runtime=runtime, handoff=True)
    assert not authorization(root, argv, runtime=runtime).deny
    with pytest.raises(recovery.DrainUnconfirmed):
        run(argv)
    approved = [*argv, "--confirm-unconfirmed", row["operatorOverride"]["fingerprint"]]
    with pytest.raises(ValueError, match="did not authorize"):
        run(approved)
    assert authorization(root, approved, runtime=runtime, agent_id="worker").deny
    assert not authorization(root, approved, runtime=runtime).deny
    assert run(approved)["released"]
    final = store.get(job["key"], reconcile=False)
    assert final["status"] == "failed" and final["cancelRequested"]
    report = final["result"]["recovery"]
    assert report["proof"] == "operator-approved-unconfirmed-drain"
    assert report["drainConfirmed"] is False
    assert report["operatorApprovalFingerprint"] == row["operatorOverride"]["fingerprint"]
    assert store._read_payload(final["result"]["previousResultRef"], 1024) == {
        "ok": False, "error": "orchard tally was interrupted"}
    with pytest.raises(ValueError, match="already final"):
        store.finish(job["key"], job["token"], {"ok": True})
    assert (root / "state/ACTIVE").read_bytes() == active
    assert mission_entry.enter(str(root), runtime, "resume", NEW, CID)["action"] == "continue"
    request = transitions.arguments(["resume", CID, "--runtime", runtime, "--project", str(root),
                                     "--session", NEW, "--request", "resume-after-approval"])
    assert not transitions.prepare({"cwd": str(root), "han_runtime": runtime, "session_id": NEW}, request).deny
    transitions.execute(request)
    assert mission.read_active(root / "state").session == NEW
    assert (root / "fruit.txt").read_bytes() == fruit and pending.read_bytes() == units


@pytest.mark.parametrize("changed", ["session", "job", "marker", "active", "live", "confirmed"])
def test_approval_cannot_be_reused_after_a_change(undrained, changed):
    root, store, job, directory = undrained()
    fingerprint = preview(job)["operatorOverride"]["fingerprint"]
    session = "different-recipient" if changed == "session" else NEW
    argv = [*args_for(job["key"], session=session, handoff=True), "--confirm-unconfirmed", fingerprint]
    assert not authorization(root, argv, session=session).deny
    expected = "no longer matches the preview"
    if changed == "job":
        store.finish(job["key"], job["token"], {"ok": False, "error": "new registry observation"},
                     status="needs-inspection")
    elif changed == "marker":
        (directory / "execution-drain.json").unlink()
    elif changed == "active":
        set_owner(root, "other-owner")
        expected = "previous ACTIVE session"
    elif changed == "live":
        (directory / "child.json").write_text(json.dumps(
            {"pid": os.getpid(), "processStart": process_start(os.getpid())}), encoding="utf-8")
        expected = "child process is still alive"
    elif changed == "confirmed":
        (directory / "execution-drain.json").write_text('{"schema":1,"status":"drained"}', encoding="utf-8")
        expected = "recovered normally"
    original = store.path.read_bytes()
    with pytest.raises(ValueError, match=expected):
        run(argv)
    assert store.path.read_bytes() == original


@pytest.mark.parametrize("blocker", ["native", "live", "invalid", "unidentified"])
def test_override_is_not_offered_for_other_blockers(undrained, blocker):
    root, store, job, directory = undrained(native=blocker == "native")
    if blocker == "live":
        (directory / "launch.json").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    elif blocker == "invalid":
        (directory / "execution-drain.json").write_text('{"unknown":true}', encoding="utf-8")
    elif blocker == "unidentified":
        for name in ("launch.json", "child.json"):
            (directory / name).unlink()
    row = preview(job)
    assert not row["releasable"] and "operatorOverride" not in row
    original = store.path.read_bytes()
    argv = [*args_for(job["key"], handoff=True), "--confirm-unconfirmed", "0" * 64]
    assert not authorization(root, argv).deny
    with pytest.raises(ValueError):
        run(argv)
    assert store.path.read_bytes() == original
