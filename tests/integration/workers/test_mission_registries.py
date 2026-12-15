"""Dispatch blocks on the supervisor. Each mission locks only its own registry."""

import json
import os
import stat
import threading
from pathlib import Path

from chef.guards import mission
from chef.infrastructure.locking import FileLock
from chef.workers import dispatch
from tests.integration.workers.test_simple_dispatch import host
from chef.mission.contracts import UNIT_HEADER
from chef.workers import controller
from chef.workers.store import Store


def _request(root):
    root.mkdir()
    (root / "source.txt").write_text("initial\n", encoding="utf-8")
    folder = root / "state" / "sample"
    folder.mkdir(parents=True)
    (folder / "mission.md").write_text("# Fictional mission\n", encoding="utf-8")
    row = dict.fromkeys(UNIT_HEADER, "sample")
    row["id"] = "U1"
    (folder / "units.tsv").write_text(
        "\t".join(UNIT_HEADER) + "\n" + "\t".join(row[name] for name in UNIT_HEADER) + "\n", encoding="utf-8")
    adapter = root / ".codex/orchestrator"
    adapter.mkdir(parents=True)
    (adapter / "adapter.json").write_text(
        json.dumps({"schema": 1, "paths": {"stateDir": "state"}, "agents": {"allow": ["chef:*"]}}), encoding="utf-8")
    (root / "state" / "ACTIVE").write_text(
        json.dumps({"id": "sample", "session": "owner", "runtime": "codex"}), encoding="utf-8")
    return {"requestId": "operation-1", "project": str(root), "ownerRuntime": "codex", "ownerSession": "owner",
            "mission": "sample", "unit": "U1", "role": "researcher", "managedExecution": True,
            "prompt": "Read the assigned fictional file.",
            "inputPaths": ["source.txt"], "files": ["source.txt"], "hostTools": ["Read", "Grep", "Glob", "Bash"],
            "hostRoles": ["chef:researcher"]}


def test_concurrent_missions_do_not_share_a_job_registry(tmp_path, monkeypatch):
    workers = tmp_path / "workers"
    gate = tmp_path / "gate"
    gate.mkdir()
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "codex"
    stub.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys, time\n"
        "from pathlib import Path\n"
        "gate = Path(os.environ['CHEF_STUB_GATE'])\n"
        "if 'login' in sys.argv:\n"
        "    print('Logged in using ChatGPT')\n"
        "    raise SystemExit(0)\n"
        "(gate / str(os.getpid())).write_text('work')\n"
        "deadline = time.time() + 20\n"
        "while time.time() < deadline and len(list(gate.iterdir())) < 2:\n"
        "    time.sleep(0.05)\n"
        "raise SystemExit(1)\n",
        encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CHEF_WORKERS_HOME", str(workers))
    monkeypatch.setenv("CHEF_STUB_GATE", str(gate))
    monkeypatch.setenv("PATH", str(stub_dir) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.delenv("CHEF_WORKERS_MODE", raising=False)
    monkeypatch.delenv("CHEF_MISSION_STORE", raising=False)
    monkeypatch.setattr(controller.backends, "candidates", lambda *args, **kwargs: [{
        "runtime": "codex", "available": True, "roles": ["researcher", "chef:researcher"],
        "tools": ["Read", "Grep", "Glob", "Bash"]}])
    seen = []
    original = FileLock.__enter__

    def enter(self):
        seen.append((threading.get_ident(), self.path))
        return original(self)

    monkeypatch.setattr(FileLock, "__enter__", enter)
    requests = [_request(tmp_path / name) for name in ("north", "south")]
    errors, results = [], {}

    def run(request):
        try:
            results[request["project"]] = controller.dispatch(request)
        except Exception as error:
            errors.append(repr(error))

    threads = [threading.Thread(target=run, args=(request,)) for request in requests]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not errors, errors
    assert all(not thread.is_alive() for thread in threads)
    assert len(list(gate.iterdir())) >= 2
    mission_locks = {os.path.realpath(request["project"] + "/state/sample/workers/registry.lock") for request in requests}
    for ident in {thread.ident for thread in threads}:
        held = mission_locks.intersection(path for owner, path in seen if owner == ident)
        assert len(held) == 1
    for request in requests:
        jobs = Store(Path(request["project"]) / "state/sample/workers").list()
        assert len(jobs) == 1 and jobs[0]["status"] == "failed"
        assert results[request["project"]]["key"] == jobs[0]["key"]
    assert Store(workers).list() == []
    load = json.loads((workers / "registry.json").read_text(encoding="utf-8"))["load"]
    assert load["runtime"] == {} and load["account"] == {}


def _stub(directory, body):
    directory.mkdir()
    path = directory / "codex"
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_cli_dispatch_blocks_until_the_worker_exits(tmp_path, monkeypatch, capsys):
    workers = tmp_path / "workers"
    stub_dir = tmp_path / "bin"
    _stub(stub_dir, "#!/usr/bin/env python3\nimport sys\n"
          "print('Logged in using ChatGPT' if 'login' in sys.argv else 'unavailable')\n"
          "raise SystemExit(0 if 'login' in sys.argv else 1)\n")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CHEF_WORKERS_HOME", str(workers))
    monkeypatch.setenv("PATH", str(stub_dir) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.delenv("CHEF_WORKERS_MODE", raising=False)
    monkeypatch.delenv("CHEF_MISSION_STORE", raising=False)
    root = tmp_path / "orchard"
    _request(root)
    monkeypatch.chdir(root)
    argv = ["U1", "--role", "researcher"]
    assert not mission.decide(host(root, argv)).deny
    assert dispatch.main(argv) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "failed" and output["unit"] == "U1" and output["role"] == "researcher"
    jobs = Store(root / "state/sample/workers").list()
    assert len(jobs) == 1 and jobs[0]["status"] == "failed"
    assert Store(workers).list() == []


def test_upgrade_drops_terminal_history_and_keeps_inflight_jobs(tmp_path, monkeypatch):
    root = tmp_path / "workers"
    root.mkdir()
    monkeypatch.setenv("CHEF_WORKERS_HOME", str(root))
    done = "a" * 64
    live = "c" * 64
    request = {"project": "/tmp", "mission": "sample", "unit": "U1", "role": "researcher",
               "inputDigest": "x", "ownerRuntime": "codex", "ownerSession": "owner"}
    route = {"runtime": "codex"}

    def job(key, status):
        return {"key": key, "token": "b" * 32, "status": status, "request": request, "route": route}

    (root / "registry.json").write_text(json.dumps({
        "schema": 1, "cursor": 0, "quality": [{"samples": 2}], "qualityJobs": [done], "serviceHealth": {},
        "jobs": {done: job(done, "completed"), live: job(live, "running")},
    }), encoding="utf-8")
    Store()
    raw = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    assert set(raw["jobs"]) == {live} and raw["jobs"][live]["status"] == "running"
    assert raw["qualityJobs"] == [] and raw["load"] == {"runtime": {}, "account": {}}
    assert raw["quality"] == [{"samples": 2}]
    Store()
    again = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    assert set(again["jobs"]) == {live}
