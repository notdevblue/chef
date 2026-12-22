import pytest

from chef.workers import controller, cli
from tests.integration.workers.test_worker_failures import project

@pytest.mark.parametrize("repeated", [True])
def test_generation_changed_during_auth_is_reprepared_once(project, monkeypatch, repeated):
    from chef.health import service as health

    generated = project.root / "generation.txt"
    generated.write_text("initial", encoding="utf-8")
    original = health.run
    calls = []

    def prepare_health(*args, **kwargs):
        result = original(*args, **kwargs)
        result["_watch"] = health.watch([str(generated)])
        return result

    def candidates(adapter, cwd, role, **options):
        calls.append(role)
        if repeated or len(calls) == 1:
            generated.write_text(str(len(calls)), encoding="utf-8")
        return [{"runtime": "grok", "available": True, "roles": [role], "tools": []}]

    monkeypatch.setattr(health, "run", prepare_health)
    monkeypatch.setattr(controller.backends, "candidates", candidates)
    monkeypatch.setattr(controller, "implementation_digest", lambda: "stable-test-implementation")
    if repeated:
        with pytest.raises(ValueError, match="generation changed repeatedly"):
            controller.dispatch(project.request(), store=project.store, launch=lambda *args: None)
        assert project.store.list() == []
    else:
        assert controller.dispatch(project.request(), store=project.store, launch=lambda *args: None)["created"]
        assert len(project.store.list()) == 1
    assert len(calls) == 2

def test_missing_logical_capability_rejects_candidate_before_launch(project, monkeypatch):
    monkeypatch.setattr(controller.backends, "candidates", lambda adapter, cwd, role, **options: [
        {"runtime": "grok", "available": True, "roles": [role], "tools": ["Read"], "capabilities": ["read.file"]}])
    request = {**project.request(), "requiredCapabilities": ["query:catalog"]}
    prepared, adapter, owner = controller.prepare(request, workers_root=project.store.root)
    candidate = controller.available_candidates(adapter, prepared, owner)[0]
    assert not candidate["available"]
    assert candidate["error"] == "required capabilities unavailable: query:catalog"
    with pytest.raises(ValueError, match="no available worker") as caught:
        controller.dispatch(request, store=project.store, launch=lambda *args: pytest.fail("unsupported worker launched"))
    reported = cli.error_payload(caught.value)
    assert reported["errorCode"] == "worker_unavailable"
    assert reported["unavailable"][0]["reason"] == "required capabilities unavailable: query:catalog"
    source_error = "read-only source changed: /fictional/notes.txt"
    monkeypatch.setattr(controller.backends, "candidates", lambda adapter, cwd, role, **options: [
        {"runtime": "grok", "available": False, "roles": [role], "tools": ["Read"], "capabilities": ["read.file"],
         "error": source_error}])
    kept = controller.available_candidates(adapter, {**prepared, "requiredCapabilities": ["verify.registered"]}, owner)[0]
    assert kept["available"] is False and kept["error"] == source_error
    with pytest.raises(ValueError, match="no available worker") as hidden:
        controller.dispatch({**request, "requestId": "operation-source", "requiredCapabilities": ["verify.registered"]},
                            store=project.store, launch=lambda *args: pytest.fail("changed source launched"))
    assert cli.error_payload(hidden.value)["unavailable"][0]["reason"] == source_error
    assert project.store.list() == []

def test_unit_dispatch_preflight_uses_the_execution_request_without_side_effects(project, monkeypatch, capsys):
    from chef.workers import admission, unit_requests
    from tests.support import scenario

    project.request(role="researcher")
    monkeypatch.setattr(cli, "Store", lambda *args: pytest.fail("preflight opened worker state"))
    monkeypatch.setattr(controller, "dispatch", lambda *args, **kwargs: pytest.fail("preflight dispatched work"))
    monkeypatch.setattr(admission, "lease", lambda *args, **kwargs: pytest.fail("preflight took admission"))
    before = {str(path): path.read_bytes() for path in project.root.rglob("*") if path.is_file()}
    argv = ["dispatch", "U1", "--role", "research", "--runtime", "claude", "--session", "owner",
            "--request-id", "dispatch-preflight", "--project", str(project.root), "--mode", "claude",
            "--profile", "sample-account", "--allowed-profile", "sample-account",
            "--allowed-profile", "backup-account", "--stage", "followup"]
    assert cli.REQUEST_PREFLIGHT_API_VERSION == 1
    args, request = cli.request_for_dispatch(argv)
    expected = unit_requests.build(args)
    expected.update(mode="claude", profile="sample-account",
                    allowedProfiles=["sample-account", "backup-account"], stage="followup")
    assert request == expected == cli.dispatch_request(args)
    assert args.logical_role == "researcher" and "managedExecution" not in request
    assert request["unit"] == "U1" and request["mission"] == "sample-mission"
    rows = [("unit-and-file", [*argv, "--request", "unread.json"]),
            ("request-file-only", ["dispatch", "--request", "unread.json"]),
            ("request-stdin-only", ["dispatch", "--request", "-"]),
            ("unsupported-option", [*argv, "--wait-seconds", "1"]),
            ("abbreviated-option", [*argv, "--allowed-prof", "sample-account"]),
            ("wrong-operation", ["status", "--key", "sample"])]
    for name, invalid in rows:
        with scenario("unit-dispatch-preflight", name), pytest.raises(ValueError):
            cli.request_for_dispatch(invalid)
    assert {str(path): path.read_bytes() for path in project.root.rglob("*") if path.is_file()} == before
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""
