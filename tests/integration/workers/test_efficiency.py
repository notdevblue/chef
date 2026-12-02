"""Isolated lifecycle and command ergonomics; never launches a real provider."""

import json
import io
import sys
from types import SimpleNamespace

import pytest

from chef.mission.unit_notes import update
from chef.verification.contracts import VerificationError
from chef.verification.plan import validate_plan
from chef.workers import controller, lifecycle, metrics, unit_requests
from chef.workers import sequence
from tests.integration.workers.test_controller import project, choose


def test_lifecycle_pins_script_and_receives_only_bounded_job_context(tmp_path):
    script = tmp_path / "callback.py"
    script.write_text('import json,sys\np=json.load(sys.stdin)\nassert "binding" not in p["route"]\n'
                      'print(json.dumps({"ok":True,"receipt":p["event"]}))\n', encoding="utf-8")
    binding = lifecycle.bind(str(tmp_path), {"lifecycle": {"argv": [sys.executable, str(script)]}})
    request = dict(project=str(tmp_path), mission="orchard", unit="U1", ownerRuntime="claude",
                   ownerSession="owner", role="dev-small", actualRole="chef:dev-small", files=[],
                   inputPaths=[], unitContract={})
    record = {"request": request, "key": "job", "token": "attempt",
              "route": {"runtime": "claude", "binding": {"profileDir": "private"}}}
    assert lifecycle.invoke(binding, "prepare", record)["receipt"] == "prepare"
    script.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="changed"):
        lifecycle.invoke(binding, "prepare", record)


def test_denied_project_preparation_never_starts_backend(project, monkeypatch):
    request = project.request()
    request["managedExecution"] = True
    choose(monkeypatch, "claude")
    record = controller.dispatch(request, store=project.store, launch=lambda *args: None)
    monkeypatch.setattr(controller.lifecycle, "invoke", lambda *args, **kw: (_ for _ in ()).throw(ValueError("denied")))
    monkeypatch.setattr(controller.backends, "run", lambda *args, **kw: pytest.fail("must not start"))
    with pytest.raises(ValueError, match="denied"):
        controller.supervise(record["key"], record["token"], store=project.store)
    assert project.store.get(record["key"])["status"] == "needs-inspection"


def test_lifecycle_nonzero_reply_retains_structured_denial(tmp_path, monkeypatch):
    script = tmp_path / "deny.py"
    script.write_text('import json\nprint(json.dumps({"ok":False,"error":"assignment scope denied"}))\nraise SystemExit(1)\n')
    binding = lifecycle.bind(str(tmp_path), {"lifecycle": {"argv": [sys.executable, str(script)]}})
    request = dict(project=str(tmp_path), mission="orchard", unit="U1", ownerRuntime="claude",
                   ownerSession="owner", role="dev-small", actualRole="chef:dev-small", files=[],
                   inputPaths=[], unitContract={})
    with pytest.raises(ValueError, match="assignment scope denied"):
        lifecycle.invoke(binding, "prepare", {"request": request, "key": "job", "token": "attempt", "route": {}})


@pytest.mark.parametrize("runtime", ["claude", "codex", "grok"])
def test_worker_hook_denial_respects_native_output_schema(runtime, monkeypatch):
    from chef.guards import mission

    output = io.StringIO()
    monkeypatch.setenv("CHEF_WORKER_CONTEXT", "fixture")
    monkeypatch.setattr(mission.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"{}")))
    monkeypatch.setattr(mission.sys, "stdout", output)
    monkeypatch.setattr(mission, "normalize_payload", lambda *args: {"han_worker": {"backend": runtime}})
    monkeypatch.setattr(mission, "log_payload", lambda *args: None)
    monkeypatch.setattr(mission, "decide", lambda *args: mission.Outcome(deny="scope denied"))
    assert mission.main(runtime) == 0
    result = json.loads(output.getvalue())
    assert result["hookSpecificOutput"]["permissionDecision"] == "deny"
    if runtime == "grok":
        assert result["decision"] == "deny"
    else:
        assert "decision" not in result


def test_auto_request_identity_is_stable_and_changes_with_intent(project):
    project.request()
    # The unit fixture deliberately uses a simple exact file scope.
    table = project.state / "sample-mission/units.tsv"
    table.write_text(table.read_text().replace("U1\tsample\tsample", "U1\tsample\tsource.txt"))
    args = SimpleNamespace(unit="U1", role="implement", runtime="claude", session="owner", request_id=None,
                           stored_brief=False, project=str(project.root), prompt=None, previous=None,
                           host_role=None, host_tool=None, required_tool=None, file=None, input_path=None,
                           review_kind=None, receipt=None, mode=None, profile=None, allowed_profile=None)
    first = unit_requests.build(args)
    assert first["requestId"] == unit_requests.build(args)["requestId"]
    args.prompt = "Correct the single finding"
    assert first["requestId"] != unit_requests.build(args)["requestId"]


def test_display_note_does_not_change_unit_contract(project):
    request = project.request()
    _, owner = controller.ownership(request, brief=True)
    folder = project.state / "sample-mission"
    before = (folder / "units.tsv").read_bytes()
    result = update(folder, {"id": "U1"}, "Short progress note", "missing")
    assert result["executionContractChanged"] is False
    assert (folder / "units.tsv").read_bytes() == before
    assert controller.ownership(request, brief=True)[1]["unitContract"] == owner["unitContract"]
    with pytest.raises(Exception, match="changed"):
        update(folder, {"id": "U1"}, "Stale replacement", "missing")


def test_metrics_uses_final_provider_counters_once():
    lines = '\n'.join(json.dumps({"type": "result", "usage": {"input_tokens": n}}) for n in [10, 20])
    assert metrics.usage(lines) == {"input_tokens": 20}
    assert metrics.usage("not json") is None
    assert metrics.usage(json.dumps({"payload": {"type": "token_count", "info": 4}})) is None


def test_finalization_cannot_change_collected_worker_evidence(project, monkeypatch):
    request = project.request()
    request["managedExecution"] = True
    choose(monkeypatch, "claude")
    record = controller.dispatch(request, store=project.store, launch=lambda *args: None)
    monkeypatch.setattr(controller.backends, "run", lambda *args, **kw: {"ok": True, "result": "done"})

    def callback(binding, event, record, **kwargs):
        if event == "finish":
            (project.root / "source.txt").write_text("changed after collection")
            return {"event": event}
        return None

    monkeypatch.setattr(controller.lifecycle, "invoke", callback)
    with pytest.raises(ValueError, match="finalization changed"):
        controller.supervise(record["key"], record["token"], store=project.store)
    assert project.store.get(record["key"])["status"] == "needs-inspection"


def test_independent_step_rejects_prior_output(tmp_path):
    (tmp_path / "source.txt").write_text("source")
    plan = {"grade": "test", "inputs": ["source.txt"], "commands": [
        {"argv": [sys.executable, "-V"], "outputs": ["source.txt"]},
        {"argv": [sys.executable, "-V"], "inputs": ["source.txt"], "outputs": [],
         "independent": True, "reusable": True}]}
    with pytest.raises(VerificationError, match="prior output"):
        validate_plan(str(tmp_path), plan, ["test"])


def test_sequence_cannot_accept_verifier_prose_without_a_receipt(project):
    from chef.mission.contracts import UNIT_HEADER
    from chef.mission.storage import read_table

    request = project.request(role="verify")
    folder = project.state / "sample-mission"
    row = read_table(folder / "units.tsv", UNIT_HEADER)[0]
    with pytest.raises(VerificationError, match="run verify successfully"):
        sequence.require_verification(request, folder, row)


def test_grok_subscription_command_does_not_require_provider_schema(tmp_path):
    from chef.workers import backends

    config = backends.role_config("grok", "dev-small")
    config["session"] = "fixture-session"
    argv = backends.command("grok", "grok", "dev-small", config, str(tmp_path), tmp_path, {})
    assert "--json-schema" not in argv
    assert "--disallowed-tools" in argv


def test_parent_edit_guard_receives_the_pinned_live_context(project, monkeypatch):
    from chef.workers import context
    from chef.runtimes.hermes import workers

    request = project.request()
    _, owner = controller.ownership(request)
    owner["files"] = ["source.txt"]
    data = {"owner": owner, "cwd": str(project.root), "backend": "grok", "role": "dev-small",
            "phase": "work", "guard": ["trusted-guard"], "contextPath": str(project.root / "context.json")}
    observed = []
    monkeypatch.setattr(workers, "project_denial", lambda payload, env=None: observed.append(env) or "")
    payload = {"cwd": str(project.root), "tool_name": "Write",
               "tool_input": {"file_path": str(project.root / "source.txt"), "content": "after"}, "han_worker": data}
    assert context.denial(payload) == ""
    assert observed[0][context.ENV] == data["contextPath"]


def test_claude_review_uses_native_structured_output(tmp_path):
    from chef.workers import backends, review_results

    config = backends.role_config("claude", "code-reviewer")
    config.update(session="fixture", structuredReview=True)
    argv = backends.command("claude", "claude", "code-reviewer", config, str(tmp_path), tmp_path, {})
    assert "--json-schema" in argv
    value = {"schema": 1, "report": "Checked", "findings": [], "resolvedIds": [], "suggestions": []}
    event = {"type": "result", "subtype": "success", "result": "", "structured_output": value}
    parsed = backends.parse_result("claude", SimpleNamespace(returncode=0, stdout=json.dumps(event), stderr=""),
                                   "code-reviewer", final_message=True)
    assert review_results.payload(parsed) == value


def test_grok_verifier_advertises_the_shell_it_can_execute(tmp_path, monkeypatch):
    from chef.workers import backends

    monkeypatch.setattr(backends, "auth", lambda *args: "grok")
    candidate = backends.candidates({}, str(tmp_path), "verifier", allowed_runtimes=["grok"])[0]
    assert "Bash" in candidate["tools"]
    config = backends.role_config("grok", "verifier")
    config["session"] = "fixture"
    argv = backends.command("grok", "grok", "verifier", config, str(tmp_path), tmp_path, {})
    assert "Bash" in argv[argv.index("--tools") + 1].split(",")
    assert "Bash" not in argv[argv.index("--disallowed-tools") + 1].split(",")


def test_structured_review_format_tool_is_scoped_to_bound_reviewers(project):
    from chef.workers import context

    request = project.request()
    _, owner = controller.ownership(request)
    data = {"owner": owner, "cwd": str(project.root), "backend": "claude", "role": "code-reviewer",
            "phase": "work", "guard": None}
    payload = {"cwd": str(project.root), "tool_name": "StructuredOutput", "tool_input": {}, "han_worker": data}
    assert context.denial(payload) == "tool is outside the assigned worker role"
    owner["structuredReview"] = True
    assert context.denial(payload) == ""
    data["role"] = "dev-small"
    assert context.denial(payload) == "tool is outside the assigned worker role"


def test_sequence_collects_each_phase_once_and_preserves_unit_state(project, monkeypatch):
    request = project.request()
    folder = project.state / "sample-mission"
    table = folder / "units.tsv"
    from chef.mission.contracts import UNIT_HEADER
    from chef.mission.storage import read_table, write_table

    rows = read_table(table, UNIT_HEADER)
    rows[0].update(status="doing", human="-", after="-")
    write_table(table, UNIT_HEADER, rows)
    original = table.read_bytes()
    def build(args):
        value = {**request, "role": args.role, "inputPaths": ["source.txt"], "files": ["source.txt"]}
        value["requestId"] = controller.digest(controller.input_snapshot(str(project.root), ["source.txt"]))
        return value

    monkeypatch.setattr(unit_requests, "build", build)
    jobs = {}
    calls = []

    def dispatch(value, **kwargs):
        key = value["role"]
        calls.append(key)
        if key == "implement":
            (project.root / "source.txt").write_text("implementation changed the researched file")
        job = {"key": key, "request": value, "status": "completed", "result": {"ok": True,
               "after": controller.input_snapshot(str(project.root), ["source.txt"]),
               "files": controller.snapshot(str(project.root), ["source.txt"])}}
        if value.get("recordReview"):
            job.update(reviewRecord={"status": "recorded"})
            job["result"]["review"] = {"findings": []}
        jobs[key] = job
        return job

    monkeypatch.setattr(controller, "dispatch", dispatch)
    monkeypatch.setattr(controller, "status", lambda key, **kw: jobs[key])
    monkeypatch.setattr(sequence, "require_verification", lambda *args: None)
    args = SimpleNamespace(unit="U1", step=["research", "implement", "verify", "review"], wait_seconds=0,
                           prompt=None, previous=None, review_kind=None, receipt=None, close_low=False,
                           mode=None, profile=None, allowed_profile=None)
    first = sequence.run(args, project.store)
    assert first["status"] == "completed" and first["unitCompletion"] == "not-recorded"
    assert sequence.run(args, project.store)["status"] == "completed"
    assert calls == ["research", "implement", "verify", "review"]
    assert table.read_bytes() == original
    (project.root / "source.txt").write_text("external change after completion")
    with pytest.raises(ValueError, match="inputs changed"):
        sequence.run(args, project.store)
    rows[0]["human"] = "waiting for a decision"
    write_table(table, UNIT_HEADER, rows)
    with pytest.raises(ValueError, match="human"):
        sequence.run(args, project.store)
