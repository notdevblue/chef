"""A real host hook admits short commands; protocol files remain Chef-owned."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from chef.guards import mission, subagents
from chef.guards.commands import readonly
from chef.infrastructure import cli_process, user_config
from chef.mission.contracts import UNIT_HEADER
from chef.workers import controller, dispatch
from chef.workers.store import Store
from tests.integration.mission.test_question_record import publish
from tests.paths import PLUGIN_ROOT
from tests.support import isolate

@pytest.fixture
def project(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "home/config.json")
    monkeypatch.setenv("CHEF_WORKERS_HOME", str(tmp_path / "workers"))
    monkeypatch.delenv("CHEF_WORKERS_MODE", raising=False)
    root = tmp_path / "orchard"
    folder = root / "state/sample"
    folder.mkdir(parents=True)
    adapter = root / ".claude/orchestrator"
    adapter.mkdir(parents=True)
    (adapter / "adapter.json").write_text(json.dumps({"schema": 1, "paths": {"stateDir": "state"},
        "agents": {"allow": ["chef:*"]}}))
    (folder / "mission.md").write_text("# Fictional orchard mission")
    rows = []
    for unit in ("R1", "R2", "R3"):
        row = dict.fromkeys(UNIT_HEADER, "sample")
        row.update(id=unit, files='["fruit.txt"]', goal="Read the fruit count", timebox="10", status="doing", docs="")
        rows.append("\t".join(row[key] for key in UNIT_HEADER))
    (folder / "units.tsv").write_text("\t".join(UNIT_HEADER) + "\n" + "\n".join(rows) + "\n")
    (folder / "spec.md").write_text("# Spec\n\nCount ripe apples.\n", encoding="utf-8")
    (root / "fruit.txt").write_text("three apples\n")
    monkeypatch.chdir(root)
    monkeypatch.setattr(controller.backends, "candidates", lambda adapter, cwd, role, **kwargs: [
        {"runtime": "codex", "available": True, "roles": [role], "tools": ["Read", "Grep", "Glob", "Bash"]}])
    launches = []

    def launch(store, job, directory):
        launches.append(job["key"])
        store.finish(job["key"], job["token"], {"ok": True, "result": "three apples"})

    monkeypatch.setattr(controller, "launch_supervisor", launch)
    return root, launches

def host(root, argv, runtime="codex", **extra):
    (root / "state/ACTIVE").write_text(json.dumps({"id": "sample", "session": "owner", "runtime": runtime}))
    command = f'"{sys.executable}" "{PLUGIN_ROOT / "chef_cli.py"}" dispatch ' + " ".join(argv)
    return {"cwd": str(root), "han_runtime": runtime, "session_id": "owner", "tool_use_id": "call-1",
            "tool_name": "Bash", "tool_input": {"command": command}, **extra}

@pytest.mark.parametrize("runtime", ["claude"])
def test_three_units_need_only_short_calls_and_repeated_calls_collect(project, runtime, capsys):
    root, launches = project
    for unit in ("R1", "R2", "R3"):
        argv = [unit, "--role", "researcher"]
        for repeat in range(2):
            call = argv
            assert not mission.decide(host(root, call, runtime, tool_use_id=f"{unit}-collect")).deny
            assert dispatch.main(call) == 0
            output = json.loads(capsys.readouterr().out)
            assert output["unit"] == unit and output["job"] and "three apples" in (root / "state/sample" / output["resultFile"]).read_text(encoding="utf-8") and not {"key", "token", "brief", "result"}.intersection(output)
            assert output["resultFile"] == f"details/dispatch/{unit}-researcher-{output['job']}.txt"
    assert len(launches) == 3
    swarm = ["R1", "--role", "researcher"]
    files = []
    for call_id in ("swarm-a", "swarm-b"):
        assert not mission.decide(host(root, swarm, runtime, tool_use_id=call_id)).deny
        assert dispatch.main(swarm) == 0
        files.append(json.loads(capsys.readouterr().out)["resultFile"])
    assert len(launches) == 5 and files[0] != files[1]
    held = {}
    original = controller.launch_supervisor

    def hold(store, job, directory):
        held.setdefault("jobs", []).append(job)
        return None

    controller.launch_supervisor = hold
    writer = ["R2", "--role", "dev-small"]
    assert not mission.decide(host(root, writer, runtime, tool_use_id="write-a")).deny
    first_write = dispatch.execute(writer)
    assert first_write["status"] == "reserved"
    assert not mission.decide(host(root, writer, runtime, tool_use_id="write-b")).deny
    assert dispatch.execute(writer)["key"] == first_write["key"]
    controller.launch_supervisor = original
    held_job = held["jobs"][0]
    Store(root / "state/sample/workers").finish(held_job["key"], held_job["token"], {"ok": True, "result": "held"})
    assert not list((root / "state/sample").glob("*.json"))
    jobs = Store(root / "state/sample/workers").list()
    assert len(jobs) == 6
    assert Store().list() == []
    spec = root / "state/sample/spec.md"
    spec.write_text("# Spec\n\nCount only ripe apples.\n", encoding="utf-8")
    retry = ["R1", "--role", "researcher", "--retry"]
    assert "several jobs" in mission.decide(host(root, retry, runtime, tool_use_id="spec-retry")).deny
    retry = ["R1", "--role", "researcher", "--retry", "--job", next(job["key"][:12] for job in jobs if job["request"]["unit"] == "R1")]
    assert not mission.decide(host(root, retry, runtime, tool_use_id="spec-retry")).deny
    capsys.readouterr()
    assert dispatch.main(retry) == 0
    capsys.readouterr()
    fresh = [item for item in Store(root / "state/sample/workers").list() if item["key"] not in {job["key"] for job in jobs}]
    assert len(fresh) == 1
    assert any(path.endswith("spec.md") for path in fresh[0]["request"]["inputPaths"])
    prompt = fresh[0]["request"]["prompt"]
    assert "Read the fruit count" in prompt
    assert "Count ripe apples." not in prompt
    assert str(spec) in prompt

def test_unhooked_foreign_worker_and_expired_commands_cannot_launch(project):
    root, launches = project
    argv = ["R1", "--role", "researcher"]
    with pytest.raises(ValueError, match="host hook") as denied:
        dispatch.execute(argv)
    assert not getattr(denied.value, "next_command", None)
    for extra in ({"session_id": "foreign"}, {"agent_id": "child"}):
        assert mission.decide(host(root, argv, **extra)).deny
    assert "R9" in mission.decide(host(root, ["R9", "--role", "researcher"])).deny
    payload = host(root, argv)
    assert not mission.decide(payload).deny
    path = dispatch.receipt_path(root, dispatch.arguments(argv), "call-1", argv)
    saved = json.loads(path.read_text())
    path.write_text(json.dumps({**saved, "createdAt": 0}))
    with pytest.raises(ValueError, match="stale") as expired:
        dispatch.execute(argv)
    assert not getattr(expired.value, "next_command", None)
    assert launches == []

def test_owner_and_unit_changes_are_checked_again_before_execution(project, monkeypatch, capsys):
    root, launches = project
    argv = ["R1", "--role", "researcher"]
    payload = host(root, argv)
    assert not mission.decide(payload).deny
    (root / "state/ACTIVE").write_text('{"id":"sample","session":"other","runtime":"codex"}')
    with pytest.raises(ValueError, match="own"):
        dispatch.execute(argv)
    assert launches == []
    assert not mission.decide(host(root, argv)).deny
    assert dispatch.execute(argv)["status"] == "completed"
    units = root / "state/sample/units.tsv"
    units.write_text(units.read_text().replace("Read the fruit count", "Read another count"))
    assert "brief changed" in mission.decide(payload).deny
    job = Store(root / "state/sample/workers").list()[0]
    marker = controller.attempt_directory(Store(root / "state/sample/workers"), job) / "review-record.json"
    blocked = {**job, "status": "completed", "reviewRecord": {
        "status": "blocked", "error": "review record refused", "path": str(marker)}}
    monkeypatch.setattr(dispatch, "execute", lambda argv: blocked)
    assert not mission.decide(host(root, argv, tool_use_id="blocked-record")).deny
    capsys.readouterr()
    assert dispatch.main(argv) == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["reviewRecord"]["error"] == blocked["reviewRecord"]["error"]
    assert printed["reviewRecord"]["path"] == str(marker)
    from chef.workers.cli import summary
    worker = summary(blocked, Store(root / "state/sample/workers"))
    assert worker["reviewRecord"]["error"] == blocked["reviewRecord"]["error"]
    assert worker["reviewRecord"]["path"] == str(marker)

def test_explicit_retry_and_status_use_the_saved_unit_handle(project, monkeypatch):
    root, launches = project
    base = ["R1", "--role", "researcher"]
    assert not mission.decide(host(root, base)).deny
    first = dispatch.execute(base)
    query = base
    assert not mission.decide(host(root, query)).deny
    assert dispatch.execute(query)["key"] == first["key"]
    retry = [*base, "--retry"]
    assert not mission.decide(host(root, retry, tool_use_id="retry-1")).deny
    second = dispatch.execute(retry)
    assert second["key"] != first["key"] and "previous" not in second["request"] and len(launches) == 2
    assert not mission.decide(host(root, retry, tool_use_id="retry-1")).deny
    assert dispatch.execute(retry)["key"] == second["key"]
    assert len(launches) == 2
    original = controller.dispatch

    def blocked(value, **kwargs):
        raise ValueError("admission stopped")

    monkeypatch.setattr(controller, "dispatch", blocked)
    failed = [*base, "--retry", "--job", second["key"][:12]]
    assert not mission.decide(host(root, failed, tool_use_id="retry-fail")).deny
    with pytest.raises(ValueError):
        dispatch.execute(failed)
    monkeypatch.setattr(controller, "dispatch", original)
    path = dispatch.receipt_path(root, dispatch.arguments(failed), "retry-fail", failed)
    saved = json.loads(path.read_text())
    assert saved["request"]["requestId"] == second["request"]["requestId"]
    assert saved["pending"]["requestId"] != second["request"]["requestId"]
    assert not mission.decide(host(root, retry, tool_use_id="retry-1")).deny
    assert dispatch.execute(retry)["key"] == second["key"]
    poisoned = {**saved["request"], "requestId": "not-admitted", "previous": second["key"]}
    path.write_text(json.dumps({**saved, "request": poisoned, "pending": None, "consumed": True}))
    recovered = [*base, "--retry", "--job", second["key"][:12]]
    assert not mission.decide(host(root, recovered, tool_use_id="retry-poison")).deny
    third = dispatch.execute(recovered)
    assert third["key"] not in (first["key"], second["key"]) and "previous" not in third["request"]
    assert len(launches) == 3

def test_plain_native_roles_need_no_worker_registration(project):
    root, _ = project
    payloads = []
    for runtime, tool, key in (("claude", "Agent", "subagent_type"), ("codex", "spawn_agent", "agent_type"),
                               ("grok", "spawn_subagent", "subagent_type")):
        payload = {"cwd": str(root), "han_runtime": runtime, "session_id": "owner", "tool_name": tool,
                   "tool_input": {key: "chef:researcher", "prompt": "Read fruit.txt",
                                      **({"model": "sonnet"} if runtime == "claude" else {})}}
        payloads.append(payload)
        assert not subagents.decide(payload).deny
    (root / "state/ACTIVE").write_text(json.dumps({"id": "sample", "session": "owner", "runtime": "claude"}), encoding="utf-8")
    for payload in payloads:
        denied = subagents.decide(payload)
        assert denied.deny and denied.code == "mission_dispatch"
        assert not subagents.decide({**payload, "session_id": "other"}).deny
    assert Store().list() == []
    assert not (user_config.path().parent / "dispatch").exists()
    publish(root / "state/sample", "confirm-A.md", "확인 A", [("범위", "pending")], answer="초안")
    assert not mission.decide(host(root, ["R1", "--role", "researcher"], tool_use_id="read-pending")).deny
    assert not mission.decide(host(root, ["R1", "--role", "dev-small"], tool_use_id="write-pending")).deny

def test_partial_work_requires_explicit_inspection_and_retry(project, monkeypatch):
    root, _ = project
    monkeypatch.setattr(controller, "launch_supervisor", lambda store, job, directory: store.finish(
        job["key"], job["token"], {"ok": False, "error": "interrupted read"}, status="needs-inspection"))
    base = ["R1", "--role", "researcher"]
    assert not mission.decide(host(root, base)).deny
    first = dispatch.execute(base)
    retry = [*base, "--retry"]
    assert "inspection" in mission.decide(host(root, retry, tool_use_id="retry-inspect")).deny
    reconcile = [*base, "--reconcile"]
    assert not mission.decide(host(root, reconcile, tool_use_id="reconcile-1")).deny
    assert dispatch.execute(reconcile)["status"] == "failed"
    assert len(list((root / "state/sample/details").glob("dispatch-inspection-*.json"))) == 1
    assert not mission.decide(host(root, retry, tool_use_id="retry-2")).deny
    assert dispatch.execute(retry)["key"] != first["key"]

def test_reconcile_records_inspection_when_mission_state_is_outside_the_project(project, monkeypatch):
    root, _ = project
    external = root.parent / "outside-state"
    (root / "state").rename(external)
    (root / "state").mkdir()
    (root / ".claude/orchestrator/adapter.json").write_text(json.dumps({
        "schema": 1, "paths": {"stateDir": str(external)}, "agents": {"allow": ["chef:*"]}}), encoding="utf-8")
    monkeypatch.setattr(controller, "launch_supervisor", lambda store, job, directory: store.finish(
        job["key"], job["token"], {"ok": False, "error": "stopped"}, status="needs-inspection"))

    def active(payload):
        (external / "ACTIVE").write_text((root / "state/ACTIVE").read_text(), encoding="utf-8")
        return payload

    base = ["R1", "--role", "researcher"]
    assert not mission.decide(active(host(root, base))).deny
    assert dispatch.execute(base)["status"] == "needs-inspection"
    reconcile = [*base, "--reconcile"]
    assert not mission.decide(active(host(root, reconcile, tool_use_id="reconcile-out"))).deny
    assert dispatch.execute(reconcile)["status"] == "failed"
    assert len(list((external / "sample/details").glob("dispatch-inspection-*.json"))) == 1

def test_unaccepted_readonly_work_can_retry_and_accepted_writes_need_inspection(project, monkeypatch):
    root, _ = project
    started, env, held = time.monotonic(), dict(os.environ), {}
    assert cli_process.run([sys.executable, "-c", "pass"], "", cwd=root, env=env, timeout=2).returncode == 0
    with pytest.raises(cli_process.Cancelled):
        cli_process.run([sys.executable, "-c", "import time; time.sleep(30)"], "", cwd=root, env=env,
                        cancelled=lambda: True)
    assert time.monotonic() - started < 2

    def launch(store, job, directory):
        held["store"] = store
        return None

    monkeypatch.setattr(controller, "launch_supervisor", launch)
    base = ["R1", "--role", "researcher"]
    assert not mission.decide(host(root, base)).deny
    reserved = dispatch.execute(base)
    assert reserved["status"] == "reserved"
    snapshot = held["store"].root / "attempts" / reserved["key"] / reserved["token"] / "adapter.json"
    assert snapshot.is_file()
    adapter_path = root / ".claude/orchestrator/adapter.json"
    adapter = json.loads(adapter_path.read_text(encoding="utf-8"))
    adapter["workers"] = {"readOnlySources": []}
    adapter_path.write_text(json.dumps(adapter), encoding="utf-8")
    (root / ".grok").mkdir()
    clock, calls, real = [0.0], [], controller.ownership
    monkeypatch.setattr(controller.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(controller, "ownership", lambda request, **kw: calls.append(clock[0]) or real(request, **kw))

    def reject(*args, cancelled, **kwargs):
        seen = len(calls)
        assert cancelled() is False and len(calls) == seen
        clock[0] = 29.9
        assert cancelled() is False and len(calls) == seen
        clock[0] = 30.0
        assert cancelled() is False and len(calls) == seen + 1
        monkeypatch.setattr(controller, "ownership", lambda *a, **k: (_ for _ in ()).throw(ValueError("lost")))
        clock[0] = 60.0
        assert cancelled() is True
        cancel = controller.attempt_directory(held["store"], reserved) / "cancel.json"
        cancel.write_text("{}", encoding="utf-8")
        assert cancelled() is True
        cancel.unlink()
        monkeypatch.setattr(controller, "ownership", real)
        (root / ".grok/session.json").write_text("{}", encoding="utf-8")
        raise ValueError("session was not accepted")

    monkeypatch.setattr(controller.backends, "run", reject)
    with pytest.raises(ValueError):
        controller.supervise(reserved["key"], reserved["token"], store=held["store"])
    assert held["store"].get(reserved["key"])["status"] == "failed"
    monkeypatch.setattr(controller, "launch_supervisor", lambda store, job, directory: store.finish(
        job["key"], job["token"], {"ok": True, "result": "three apples"}))
    retry = [*base, "--retry"]
    assert not mission.decide(host(root, retry, tool_use_id="retry-unaccepted")).deny
    assert dispatch.execute(retry)["status"] == "completed"

    def accept(*args, context_dir, **kwargs):
        (root / "fruit.txt").write_text("changed\n", encoding="utf-8")
        (Path(context_dir) / "startup.json").write_text("{}", encoding="utf-8")
        return {"ok": False}

    monkeypatch.setattr(controller.backends, "run", accept)
    monkeypatch.setattr(controller, "launch_supervisor", launch)
    writer = ["R2", "--role", "dev-small"]
    assert not mission.decide(host(root, writer, tool_use_id="writer")).deny
    pending = dispatch.execute(writer)
    assert controller.supervise(pending["key"], pending["token"], store=held["store"])["status"] == "needs-inspection"


def test_dispatch_rejects_protected_or_directory_unit_files(project):
    root, launches = project
    folder = root / "state/sample"
    (folder / "verification").mkdir()
    text = (folder / "units.tsv").read_text(encoding="utf-8")
    (folder / "units.tsv").write_text(text.replace('["fruit.txt"]', "fruit.txt,state/sample/verification/", 1),
                                      encoding="utf-8")
    denied = mission.decide(host(root, ["R1", "--role", "dev-small"], tool_use_id="bad-files")).deny
    assert denied and "verification" in denied
    assert launches == []


def test_dispatch_rejects_unresolved_adapter_placeholder(project):
    root, launches = project
    path = root / ".claude/orchestrator/adapter.json"
    adapter = json.loads(path.read_text(encoding="utf-8"))
    adapter["workers"] = {"readOnlyQueries": {"catalog": {
        "command": [sys.executable, "query.py"],
        "authorityFiles": {"{slot}/policy.json": "generated"},
    }}}
    path.write_text(json.dumps(adapter), encoding="utf-8")
    outcome = mission.decide(host(root, ["R1", "--role", "researcher"], tool_use_id="unresolved-slot"))
    denied = outcome.deny
    assert denied and "slot" in denied and "readOnlyQueries" in denied
    assert mission.render_output(outcome)["hookSpecificOutput"].get("errorCode") == "unresolved_slot"
    assert launches == []
    from chef.cli import doctor
    from chef.health import service as health
    checked = health.run(str(root), "claude", materialize=False, providers=False)
    assert any(row.get("level") == "WARN" and "readOnlyQueries" in row.get("text", "")
               and "slot" in row.get("text", "") for row in checked.get("checks", []))
    report = doctor.Report()
    doctor.check_adapter(report, "orchard", str(path), [str(root)], "claude")
    assert not any(row["level"] == "WARN" and "{slot}" in row["text"] for row in report.rows)
    from chef.health import cli as health_cli
    from chef.infrastructure.errors import UsageError
    try:
        health.run(str(root), "claude", repair=True, providers=False)
    except UsageError as error:
        assert error.code == "unresolved_slot"
    else:
        raise AssertionError("unbound repair must fail closed")
    assert health_cli.main(["--runtime", "claude", "--project", str(root), "--repair"]) == 1

