"""Stopped reservations and ACTIVE transitions use distinct, fenced authority."""

import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from chef.cli import mission_entry
from chef.guards import mission
from chef.health import service
from chef.mission import recovery, state, transitions
from chef.mission.contracts import StateError
from chef.verification.execution import process_start
from chef.workers import admission, controller, dispatch
from chef.workers.store import Store
from tests.integration.workers.test_simple_dispatch import host, project
from tests.paths import PLUGIN_ROOT

OLD = "previous-owner"
NEW = "replacement-owner"
CID = "sample"


def set_owner(root, session, runtime="codex"):
    mission.write_active(root / "state", mission.Active(CID, session, "2026-01-01T00:00:00+00:00", runtime=runtime))


def candidates():
    return [{"runtime": "codex", "available": True, "roles": ["dev-small"], "tools": []}]


@pytest.fixture
def stopped_pids():
    result = []
    for _ in range(3):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            result.append({"pid": child.pid, "processStart": process_start(child.pid)})
        finally:
            child.kill()
            child.wait(timeout=10)
    return result


def reserve(root, stopped_pids, *, native=False, previous_result=True, unit="R1", owner=OLD,
            owner_runtime="codex", start=True, mission_id=CID):
    request = {"project": str(root), "mission": mission_id, "unit": unit, "role": "dev-small",
               "inputDigest": "old", "unitContract": "retired-contract", "ownerRuntime": owner_runtime,
               "ownerSession": owner, "files": ["fruit.txt"], "inputPaths": [], "beforeFiles": {"fruit.txt": "old"}}
    store = Store()
    record = store.reserve(request, candidates())
    if start:
        store.start(record["key"], record["token"], stopped_pids[0]["pid"])
    if previous_result:
        store.finish(record["key"], record["token"], {"ok": False, "error": "worker implementation changed during execution"},
                     status="needs-inspection")
    directory = controller.attempt_directory(store, record)
    for name, value in (("launch.json", stopped_pids[1]), ("child.json", stopped_pids[2])):
        (directory / name).write_text(json.dumps(value), encoding="utf-8")
    if native:
        (directory / "native.json").write_text('{"mode":"native"}', encoding="utf-8")
    return store, record, directory


def args_for(key, *, session=NEW, runtime="codex", apply=True, handoff=False, force=False):
    argv = ["--runtime", runtime, "--mission", CID, "--job", key]
    if apply:
        argv += ["--session", session, "--apply"]
    if handoff:
        argv += ["--handoff-from", OLD]
    if force:
        argv.append("--force-takeover")
    return argv


def unconfirmed(directory):
    (directory / "execution-drain.json").write_text(
        json.dumps({"schema": 1, "status": "unconfirmed"}), encoding="utf-8")


def authorization(root, argv, *, session=NEW, runtime="codex", agent_id=None):
    command = f'"{sys.executable}" "{PLUGIN_ROOT / "chef_cli.py"}" mission recover ' + " ".join(argv)
    payload = {"cwd": str(root), "han_runtime": runtime, "session_id": session,
               "tool_name": "Bash", "tool_input": {"command": command}}
    if agent_id:
        payload["agent_id"] = agent_id
    return mission.decide(payload)


@pytest.mark.parametrize("runtime", ["claude", "codex", "grok"])
def test_pre_handoff_legacy_update_release_unblocks_health(project, stopped_pids, runtime):
    root, _ = project
    set_owner(root, OLD, runtime)
    store, job, _ = reserve(root, stopped_pids, owner_runtime=runtime)
    original = store.path.read_bytes()
    active = (root / "state/ACTIVE").read_bytes()
    assert service._store_busy(root, store.root, required=True)
    preview = args_for(job["key"], runtime=runtime, handoff=True, apply=False)
    assert recovery.run(recovery.options(preview), preview)["jobs"][0]["releasable"]
    assert store.path.read_bytes() == original
    argv = args_for(job["key"], runtime=runtime, handoff=True)
    assert not authorization(root, argv, runtime=runtime).deny
    assert recovery.run(recovery.options(argv), argv)["released"]
    final = store.get(job["key"])
    assert final["status"] == "failed"
    assert final["request"]["ownerSession"] == OLD
    assert final["result"]["recovery"]["unitContract"] == "retired-contract"
    assert final["result"]["recovery"]["files"]["fruit.txt"] != "old"
    assert store._read_payload(final["result"]["previousResultRef"], 1024)["error"] == "worker implementation changed during execution"
    assert (root / "state/ACTIVE").read_bytes() == active
    assert not service._store_busy(root, store.root, required=True)
    assert not authorization(root, argv, runtime=runtime).deny
    assert recovery.run(recovery.options(argv), argv)["released"]  # idempotent after a lost response


def test_active_owner_reclaims_old_native_reservation_without_collection(project, stopped_pids):
    root, _ = project
    set_owner(root, NEW)
    store, job, directory = reserve(root, stopped_pids, native=True, owner_runtime="claude",
                                    previous_result=False, start=False)
    for marker in ("launch.json", "child.json"):
        (directory / marker).unlink()
    assert not (directory / "native-collected.json").exists()
    previous = store.get(job["key"], reconcile=False)
    assert previous["pid"] == os.getpid() and previous["status"] == "reserved"
    fresh = {**job["request"], "ownerRuntime": "codex", "ownerSession": NEW, "inputDigest": "new"}
    with pytest.raises(ValueError, match="file scope conflicts"):
        controller.check_conflicts(store, fresh)
    with pytest.raises(ValueError, match="does not own"):
        controller.ownership(job["request"])
    with pytest.raises(ValueError, match="brief changed"):
        controller.recover_owner(job["key"], job["token"], "codex", NEW, store=store)
    argv = args_for(job["key"])
    assert not authorization(root, argv).deny
    assert recovery.run(recovery.options(argv), argv)["released"]
    final = store.get(job["key"])
    assert final["cancelRequested"]
    assert final["request"]["ownerRuntime"] == "claude"
    assert final["result"]["recovery"]["proof"] == "active-owner-reclaim"
    assert not (directory / "native-collected.json").exists()
    controller.check_conflicts(store, fresh)
    with pytest.raises(ValueError, match="cannot be rebound"):
        store.recover_owner(job["key"], job["token"], owner_runtime="codex", owner_session=NEW)
    with pytest.raises(ValueError, match="already final"):
        store.finish(job["key"], job["token"], {"ok": True})


def test_same_session_native_reservation_still_needs_stop_or_collection(project, stopped_pids):
    root, _ = project
    set_owner(root, NEW)
    store, job, _ = reserve(root, stopped_pids, native=True, owner=NEW, previous_result=False)
    argv = args_for(job["key"])
    assert not authorization(root, argv).deny
    with pytest.raises(ValueError, match="native host has not confirmed"):
        recovery.run(recovery.options(argv), argv)
    assert store.get(job["key"], reconcile=False)["status"] == "running"


def test_old_live_child_blocks_reclaim_and_interrupted_write_can_retry(project, stopped_pids, monkeypatch):
    root, _ = project
    set_owner(root, NEW)
    store, job, directory = reserve(root, stopped_pids, previous_result=False)
    argv = args_for(job["key"])
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        (directory / "child.json").write_text(
            json.dumps({"pid": child.pid, "processStart": process_start(child.pid)}), encoding="utf-8")
        assert not authorization(root, argv).deny
        with pytest.raises(ValueError, match="child process is still alive"):
            recovery.run(recovery.options(argv), argv)
    finally:
        child.kill()
        child.wait(timeout=10)
    assert store.get(job["key"], reconcile=False)["status"] == "running"
    assert not authorization(root, argv).deny

    def interrupt(*args, **kwargs):
        raise OSError("publication interrupted")

    original = store.path.read_bytes()
    with monkeypatch.context() as changed:
        changed.setattr(Store, "_write", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            recovery.run(recovery.options(argv), argv)
    assert store.path.read_bytes() == original
    assert not authorization(root, argv).deny
    assert recovery.run(recovery.options(argv), argv)["released"]


@pytest.mark.parametrize("other", ["mission", "workspace"])
def test_active_owner_cannot_reclaim_unrelated_reservations(project, stopped_pids, other, tmp_path):
    root, _ = project
    set_owner(root, NEW)
    older_workspace = tmp_path / "another-orchard" if other == "workspace" else root
    older_workspace.mkdir(exist_ok=True)
    store, job, _ = reserve(older_workspace, stopped_pids, native=True,
                            mission_id="other-mission" if other == "mission" else CID)
    argv = args_for(job["key"])
    assert not authorization(root, argv).deny
    original = store.path.read_bytes()
    with pytest.raises(ValueError, match="authorized workspace and mission"):
        recovery.run(recovery.options(argv), argv)
    assert store.path.read_bytes() == original


def test_apply_rejects_missing_receipt_worker_wrong_caller_and_changed_active(project, stopped_pids):
    root, _ = project
    set_owner(root, OLD)
    store, job, _ = reserve(root, stopped_pids)
    argv = args_for(job["key"], handoff=True)
    with pytest.raises(ValueError, match="did not authorize"):
        recovery.run(recovery.options(argv), argv)
    assert authorization(root, argv, session="unrelated").deny
    worker = authorization(root, argv, agent_id="worker-identity")
    assert worker.deny
    assert not authorization(root, argv).deny
    set_owner(root, "another-session")
    with pytest.raises(ValueError, match="previous ACTIVE session"):
        recovery.run(recovery.options(argv), argv)
    assert store.get(job["key"], reconcile=False)["status"] == "needs-inspection"


def test_native_activity_preview_never_clears_unconfirmed_host_activity(project):
    root, _ = project
    set_owner(root, NEW)
    argv = ["--runtime", "codex", "--mission", CID]
    with pytest.raises(RuntimeError, match="host interrupted"):
        with admission.activity(root, "synthetic-native", owner={"runtime": "hermes", "session": OLD, "mission": CID}):
            raise RuntimeError("host interrupted")
    view = recovery.run(recovery.options(argv), argv)
    assert view["nativeActivityPending"]
    assert admission.activity_busy(root)


def test_force_close_does_not_erase_competing_new_active(project, monkeypatch):
    root, _ = project
    set_owner(root, OLD)
    ctx = state.Context({}, str(root / "state"), CID, "codex", str(root))
    args = SimpleNamespace(hours=1, force_close_stale=True, keep_state=True, reason="test")

    def staleness(*_):
        set_owner(root, NEW)  # Simulate an external writer ignoring the lock.
        return SimpleNamespace(stale=True, hours=2, last=time.time() - 7200, limit=1)

    monkeypatch.setattr(mission, "staleness", staleness)
    with pytest.raises(StateError, match="ACTIVE changed"):
        state.cmd_close_stale(ctx, args)
    assert mission.read_active(ctx.state_dir).session == NEW



def test_retry_does_not_resume_a_released_attempt_from_old_owner(project, stopped_pids):
    root, launches = project
    argv = ["R1", "--role", "researcher"]
    payload = host(root, argv)
    assert not mission.decide(payload).deny
    job = dispatch.execute(argv)
    # The durable registry, rather than a transient caller variable, carries
    # the released status and typed result used to classify subsequent retry.
    store = Store()
    with store._lock():
        registry = store._read()
        original = registry["jobs"][job["key"]]
        original.pop("resultRef", None)
        original.update(status="failed", result={"ok": False, "errorCode": "reservation_released"})
        original["request"] = store._load_request(original)
        original["request"]["ownerSession"] = OLD
        original.pop("requestRef")
        store._write(registry)
    status = [*argv, "--status"]
    payload = host(root, status, tool_use_id="released-status")
    assert not mission.decide(payload).deny
    assert dispatch.execute(status)["request"]["ownerSession"] == OLD
    retry = [*argv, "--retry"]
    payload = host(root, retry, tool_use_id="new-call")
    assert not mission.decide(payload).deny
    result = dispatch.execute(retry)
    assert result["status"] == "completed"
    assert result["key"] != job["key"]
    assert "previous" not in result["request"]
    assert len(launches) == 2


def test_pid_reuse_does_not_turn_the_old_stopped_attempt_into_a_live_one(project, stopped_pids):
    root, _ = project
    set_owner(root, NEW)
    store, job, directory = reserve(root, stopped_pids)
    current = process_start(os.getpid())
    if current is None:
        pytest.skip("process incarnation is not observable on this platform")
    identity = {"pid": os.getpid(), "processStart": "not-the-current-incarnation"}
    (directory / "child.json").write_text(json.dumps(identity), encoding="utf-8")
    argv = args_for(job["key"])
    assert not authorization(root, argv).deny
    assert recovery.run(recovery.options(argv), argv)["released"]
    assert store.get(job["key"])["status"] == "failed"


def test_other_runtime_force_takeover_unblocks_resume(project, stopped_pids, monkeypatch):
    root, _ = project
    set_owner(root, OLD)
    store, job, directory = reserve(root, stopped_pids)
    unconfirmed(directory)
    _, other, other_directory = reserve(root, stopped_pids, unit="R2")
    unconfirmed(other_directory)
    fruit = (root / "fruit.txt").read_bytes()
    active_bytes = (root / "state/ACTIVE").read_bytes()
    units = (root / "state/sample/units.tsv").read_bytes()

    def health_from_real_registry(*args, **kwargs):
        busy = service._store_busy(root, store.root, required=True)
        return {"status": "busy" if busy else "healthy"}

    monkeypatch.setattr(service, "run", health_from_real_registry)
    monkeypatch.setattr(service, "public", lambda value: value)
    blocked = mission_entry.enter(str(root), "grok", "resume", NEW, CID)
    assert blocked["action"] == "needs-input"
    assert blocked["takeover"]["available"] is True and blocked["takeover"]["anyRuntime"] is True
    preview = args_for(job["key"], runtime="grok", handoff=True, apply=False)
    viewed = recovery.run(recovery.options(preview), preview)["jobs"][0]
    assert viewed["releasable"] is False and viewed["forceTakeover"] is True
    held = args_for(job["key"], runtime="grok", handoff=True)
    assert not authorization(root, held, runtime="grok").deny
    with pytest.raises(recovery.DrainUnconfirmed):
        recovery.run(recovery.options(held), held)
    assert store.get(job["key"], reconcile=False)["status"] == "needs-inspection"
    argv = args_for(job["key"], runtime="grok", handoff=True, force=True)
    assert not authorization(root, argv, runtime="grok").deny
    assert recovery.run(recovery.options(argv), argv)["released"]
    final = store.get(job["key"])
    assert final["status"] == "failed"
    assert final["result"]["errorCode"] == "reservation_released"
    assert final["result"]["recovery"]["proof"] == "operator-force-takeover"
    assert final["result"]["recovery"]["drainConfirmed"] is False
    assert tuple(final["result"]["recovery"]["discarded"]) == recovery.DISCARDED
    assert tuple(final["result"]["recovery"]["kept"]) == recovery.KEPT
    assert final["request"]["ownerRuntime"] == "codex" and final["request"]["ownerSession"] == OLD
    assert store._read_payload(final["result"]["previousResultRef"], 1024)["error"] == "worker implementation changed during execution"
    assert (root / "state/ACTIVE").read_bytes() == active_bytes
    assert (root / "fruit.txt").read_bytes() == fruit
    assert (root / "state/sample/units.tsv").read_bytes() == units
    assert mission_entry.enter(str(root), "grok", "resume", NEW, CID)["action"] == "needs-input"
    resumed = mission_entry.enter(str(root), "grok", "resume", NEW, CID, force_takeover=True)
    assert resumed["action"] == "continue"
    assert other["key"] in resumed["takeover"]["releasedJobs"]
    assert store.get(other["key"])["status"] == "failed"
    assert mission.read_active(root / "state").session == OLD
    request = transitions.arguments(["resume", CID, "--runtime", "grok", "--project", str(root),
                                     "--session", NEW, "--request", "resume-after-recovery"])
    outcome = transitions.prepare({"cwd": str(root), "han_runtime": "grok", "session_id": NEW}, request)
    assert not outcome.deny
    transitions.execute(request)
    assert mission.read_active(root / "state").session == NEW
    assert mission.read_active(root / "state").runtime == "grok"
