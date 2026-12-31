"""Managed startup uses provider sessions, never model text or a shell probe."""

import io
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from chef.guards import adapters, mission
from chef.locations import PLUGIN_ROOT
from chef.roles import tool_policy
from chef.workers import backends, context, identity

@pytest.mark.parametrize("runtime", backends.RUNTIMES)
def test_worker_denial_uses_only_the_supported_permission_shape(runtime, monkeypatch, capsys):
    monkeypatch.setenv(context.ENV, "fixture")
    monkeypatch.setattr(adapters.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"{}")))
    monkeypatch.setattr(adapters, "normalize_payload", lambda payload, runtime: payload)
    monkeypatch.setattr(adapters, "log_payload", lambda payload: None)
    monkeypatch.setattr(mission, "decide", lambda payload: mission.Outcome(deny="Scoped edit denied"))
    assert mission.main(runtime) == 0
    assert json.loads(capsys.readouterr().out) == {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "Scoped edit denied"}}

def test_grok_proposal_worker_keeps_a_sandboxed_shell(tmp_path, monkeypatch):
    config = {"instructions": "Read the orchard handbook.", "model": "inherit", "effort": "inherit", "session": "sample"}
    tail = (config, str(tmp_path), tmp_path, {})
    shell_queries = backends.read_operations.instructions()
    for role in ("dev-small", "dev-medium"):
        argv = backends.command("grok", "grok", role, *tail)
        assert argv[argv.index("--tools") + 1].split(",") == list(tool_policy.tools("grok", role))
        denied = argv[argv.index("--disallowed-tools") + 1].split(",")
        assert "Bash" not in denied and "run_terminal_cmd" not in denied
        assert "--allow" not in argv
        assert argv[argv.index("--permission-mode") + 1] == "bypassPermissions"
        if os.name != "nt":
            assert argv[argv.index("--sandbox") + 1] == tool_policy.grok_sandbox(role)
        assert shell_queries in backends.role_config("grok", role)["instructions"]
    assert shell_queries in backends.role_config("claude", "dev-small")["instructions"]
    verifier = backends.command("grok", "grok", "verifier", *tail)
    assert verifier[verifier.index("--tools") + 1].split(",") == list(tool_policy.tools("grok", "verifier"))
    if os.name != "nt":
        assert verifier[verifier.index("--sandbox") + 1] == tool_policy.grok_sandbox("verifier")
    assert "--json-schema" in argv, "Grok still returns scoped edit proposals"
    for role, owner in (
        ("researcher", {}), ("code-reviewer", {}), ("reviewer-small", {}),
        ("verifier", {"supervisedVerification": True}),
    ):
        read = backends.command("grok", "grok", role, *tail, worker_data={"owner": owner})
        names = read[read.index("--tools") + 1].split(",")
        assert names == list(tool_policy.tools("grok", role))
        assert "run_terminal_cmd" in names
        assert "Bash" not in read[read.index("--disallowed-tools") + 1].split(",")
        assert "--json-schema" not in read
        assert read[read.index("--permission-mode") + 1] == "bypassPermissions"
        if os.name != "nt":
            assert read[read.index("--sandbox") + 1] == tool_policy.grok_sandbox(role)
    assert "--json-schema" not in backends.command("grok", "grok", "dev-small", *tail, json_schema=False)
    home = tmp_path / "grok-home"
    home.mkdir()
    auth = home / "auth.json"
    env = {"GROK_HOME": str(home)}
    xai_scope = "https://auth.x.ai::00000000-0000-4000-8000-000000000001"

    def write_auth(store):
        auth.write_text(json.dumps(store), encoding="utf-8")

    write_auth({"cursor::session": {"auth_mode": "oidc", "oidc_issuer": "https://cursor.com"}})
    assert backends.grok_native_schema(env) is False
    write_auth({"cursor::session": {"auth_mode": "oidc"}})
    assert backends.grok_native_schema(env) is False
    write_auth({xai_scope: {"auth_mode": "oidc", "oidc_issuer": "https://auth.x.ai"}})
    assert backends.grok_native_schema(env) is True
    write_auth({"login": {"auth_mode": "api_key"}})
    assert backends.grok_native_schema(env) is True
    write_auth({"login": {"auth_mode": "web_login"}})
    assert backends.grok_native_schema(env) is True
    write_auth({"login": {"auth_mode": "api_key", "oidc_issuer": "https://cursor.com"}})
    assert backends.grok_native_schema(env) is False
    write_auth({"login": {"auth_mode": "oidc", "oidc_issuer": "https://example.test"}})
    assert backends.grok_native_schema(env) is False
    write_auth({"auth_mode": "oidc", "oidc_issuer": "https://auth.x.ai"})
    assert backends.grok_native_schema(env) is True
    mixed = {
        "cursor::session": {"auth_mode": "oidc", "oidc_issuer": "https://cursor.com"},
        xai_scope: {"auth_mode": "oidc", "oidc_issuer": "https://auth.x.ai"},
    }
    write_auth(mixed)
    assert backends.grok_native_schema(env) is False
    override = tmp_path / "selected-auth.json"
    override.write_text(json.dumps({xai_scope: {"auth_mode": "oidc", "oidc_issuer": "https://auth.x.ai"}}),
                        encoding="utf-8")
    assert backends.grok_native_schema({**env, "GROK_AUTH_PATH": str(override)}) is True
    write_auth({})
    assert backends.grok_native_schema(env) is False
    auth.unlink()
    assert backends.grok_native_schema(env) is False
    auth.write_text("{", encoding="utf-8")
    assert backends.grok_native_schema(env) is False
    real = home / "real-auth.json"
    real.write_text("{}", encoding="utf-8")
    auth.unlink()
    auth.symlink_to(real)
    assert backends.grok_native_schema(env) is False
    auth.unlink()
    write_auth(mixed)
    workspace = tmp_path / "orchard"
    state = workspace / "state"
    state.mkdir(parents=True)
    fruit = workspace / "fruit.txt"
    fruit.write_text("one\n", encoding="utf-8")
    (state / "ACTIVE").write_text(json.dumps({"id": "fixture", "session": "owner", "runtime": "claude"}), encoding="utf-8")
    monkeypatch.setenv("GROK_HOME", str(home))
    monkeypatch.delenv("GROK_AUTH_PATH", raising=False)
    monkeypatch.setattr(backends, "auth", lambda *_: "grok")
    monkeypatch.setattr(backends.releases, "require_compatible", lambda *args, **kwargs: None)
    monkeypatch.setattr(backends, "role_config", lambda *_: {
        "instructions": "Read the orchard handbook.", "model": "inherit", "effort": "inherit"})
    monkeypatch.setattr(backends.observations, "collect", lambda *a, **k: {})
    monkeypatch.setattr(backends.edits, "authorize", lambda *a, **k: None)
    owner = {"runtime": "claude", "session": "owner", "mission": "fixture", "state": str(state), "files": ["fruit.txt"]}

    def accept(argv, _prompt, *, env, **kwargs):
        data = json.loads(Path(env[context.ENV]).read_text(encoding="utf-8"))
        session = data["expectedSession"]
        with monkeypatch.context() as hook:
            hook.setenv(context.ENV, env[context.ENV])
            context.normalize({"hook_event_name": "SessionStart", "session_id": session, "cwd": str(workspace)}, "grok")
        proposal = {"summary": "counted", "changes": [{
            "path": "fruit.txt", "beforeSha256": backends.edits.file_hash(fruit), "content": "two\n"}]}
        recorded = Path(data["contextPath"]).parent / identity.SESSION_FILE
        assert recorded.is_file() and identity.observed_session(data) == session
        text = "```json\n" + json.dumps(proposal) + "\n```"
        row = {"type": "result", "subtype": "success", "result": text, "session_id": session}
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(row))

    calls = []

    def cursor_login(argv, prompt, *, env, **kwargs):
        calls.append((list(argv), Path(argv[argv.index("--prompt-file") + 1]).read_text(encoding="utf-8")))
        assert "--json-schema" not in argv
        return accept(argv, prompt, env=env)

    monkeypatch.setattr(backends.process, "run", cursor_login)
    ran = backends.run("grok", "dev-small", "Count the fruit.", cwd=str(workspace), owner=owner,
                       context_dir=tmp_path / "cursor-attempt")
    assert ran["ok"] is True and ran["result"] == "counted" and fruit.read_text(encoding="utf-8") == "two\n"
    schema = json.dumps(backends.edits.SCHEMA, separators=(",", ":"))
    assert len(calls) == 1 and schema in calls[0][1]
    assert ran["session_id"] == calls[0][0][calls[0][0].index("--session-id") + 1]

    write_auth({xai_scope: {"auth_mode": "oidc", "oidc_issuer": "https://auth.x.ai"}})
    fruit.write_text("one\n", encoding="utf-8")
    launched = []

    def xai_login(argv, prompt, *, env, **kwargs):
        launched.append((list(argv), Path(argv[argv.index("--prompt-file") + 1]).read_text(encoding="utf-8")))
        assert "--json-schema" in argv
        return accept(argv, prompt, env=env)

    monkeypatch.setattr(backends.process, "run", xai_login)
    native = backends.run("grok", "dev-small", "Count the fruit.", cwd=str(workspace), owner=owner,
                          context_dir=tmp_path / "xai-attempt")
    assert native["ok"] is True and fruit.read_text(encoding="utf-8") == "two\n" and len(launched) == 1
    assert schema not in launched[0][1]
    assert native["session_id"] == launched[0][0][launched[0][0].index("--session-id") + 1]

def test_claude_projects_native_permissions_without_their_unrelated_hooks(tmp_path, monkeypatch):
    source = tmp_path / "selected.json"
    source.write_text(json.dumps({
        "permissions": {"deny": ["Bash(secret *)"], "ask": ["Bash(prompt *)"],
                        "allow": ["Bash(test *)"]},
        "hooks": {"PreToolUse": [{"hooks": [{"command": "unrelated-native-hook"}]}]},
    }), encoding="utf-8")
    monkeypatch.setattr(backends.claude, "selected_settings", lambda *_: [source])
    config = {"instructions": "Test", "model": "inherit", "effort": "inherit", "session": "sample"}
    argv = backends.command("claude", "native", "dev-small", config, str(tmp_path), tmp_path, {})
    assert "Bash" in argv[argv.index("--tools") + 1].split(",")
    assert "Bash" not in argv[argv.index("--allowedTools") + 1].split(",")
    effective = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    permissions = effective["permissions"]
    assert permissions["allow"][-1] == "Bash(test *)" and "Bash" not in permissions["allow"]
    assert "Bash(secret *)" in permissions["deny"] and permissions["ask"] == ["Bash(prompt *)"]
    assert "unrelated-native-hook" not in json.dumps(effective)
    assert set(effective["hooks"]) == {"SessionStart", "PreToolUse"}
    adapter = tmp_path / ".claude/orchestrator"
    adapter.mkdir(parents=True)
    (adapter / "adapter.json").write_text(json.dumps({
        "schema": 1, "verify": {"coordinatorChecks": [
            {"grade": "lint", "commands": [{"argv": ["python", "crate_lint.py"], "cwd": ".",
                                           "tools": {"python": "0" * 64}}]}]},
    }), encoding="utf-8")
    backends.command("claude", "native", "dev-small", config, str(tmp_path), tmp_path, {})
    allowed = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    assert any(rule.endswith("(python crate_lint.py)") for rule in allowed)
    assert "Bash(secret *)" in json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]

@pytest.mark.parametrize("pre_tool_trust", ("trusted", "untrusted"))
def test_codex_native_writer_hook_trust_is_separate_from_startup(pre_tool_trust):
    from chef.workers import codex_hooks

    path = PLUGIN_ROOT / "codex/hooks.json"
    manifest = json.loads(path.read_bytes())["hooks"]
    selectors = {"SessionStart": "session_rules.py", "PreToolUse": "mission_guard.py"}
    rows = []
    for name, script in selectors.items():
        for group in manifest[name]:
            for handler in group["hooks"]:
                command = handler.get("commandWindows" if os.name == "nt" else "command") or handler["command"]
                if script not in command or (pre_tool_trust is None and name == "PreToolUse"):
                    continue
                rows.append({"eventName": name[0].lower() + name[1:], "handlerType": "command",
                             "source": "plugin", "enabled": True, "matcher": group["matcher"],
                             "sourcePath": str(path), "command": command.replace("${PLUGIN_ROOT}", str(PLUGIN_ROOT)),
                             "currentHash": "native", "trustStatus": pre_tool_trust if name == "PreToolUse" else "trusted"})
    if pre_tool_trust == "trusted":
        codex_hooks.require_writer_hooks(rows)
    else:
        with pytest.raises(ValueError, match="trusted Chef PreToolUse"):
            codex_hooks.require_writer_hooks(rows)

@pytest.mark.parametrize("runtime", ["claude"])
@pytest.mark.parametrize("event", ("none", "actual", "mismatch"))
def test_only_real_session_start_accepts_the_model_result(runtime, event, tmp_path, monkeypatch):
    workspace = tmp_path / "project"
    state = workspace / "state"
    state.mkdir(parents=True)
    owner = {"runtime": "claude", "session": "owner", "mission": "fixture", "state": str(state)}
    (state / "ACTIVE").write_text(json.dumps({"id": "fixture", "session": "owner", "runtime": "claude"}),
                                  encoding="utf-8")
    monkeypatch.setattr(backends, "auth", lambda *_: "native")
    monkeypatch.setattr(backends, "role_config", lambda *_: {
        "instructions": "Read the orchard handbook.", "model": "inherit", "effort": "inherit"})
    monkeypatch.setattr(backends.observations, "collect", lambda *a, **k: {})
    calls = []

    def actual_tool_event(argv, prompt, *, env, **kwargs):
        from pathlib import Path

        calls.append(argv)
        contents = Path(env[context.ENV]).read_text(encoding="utf-8")
        data = json.loads(contents)
        session = data.get("expectedSession") or "observed-codex"
        if event != "none":
            with monkeypatch.context() as hook:
                hook.setenv(context.ENV, env[context.ENV])
                context.normalize({"hook_event_name": "SessionStart", "session_id": session,
                                   "cwd": str(workspace)}, runtime)
        if event == "mismatch":
            session = "other-native-session"
        if runtime == "codex":
            rows = [{"type": "thread.started", "thread_id": session},
                    {"type": "item.completed", "item": {"type": "agent_message", "text": "I am ready"}},
                    {"type": "turn.completed"}]
        else:
            rows = [{"type": "result", "subtype": "success", "result": "I am ready", "session_id": session}]
        return SimpleNamespace(returncode=0, stderr="", stdout="\n".join(json.dumps(row) for row in rows))

    monkeypatch.setattr(backends.process, "run", actual_tool_event)
    args = (runtime, "researcher", "Check fruit totals.")
    kwargs = {"cwd": str(workspace), "owner": owner, "context_dir": tmp_path / "attempt"}
    if event == "actual":
        assert backends.run(*args, **kwargs)["ok"]
    else:
        error = "did not acknowledge SessionStart" if event == "none" else "output differs"
        with pytest.raises(ValueError, match=error):
            backends.run(*args, **kwargs)
        if runtime == "grok" and event == "none":
            def warned_without_session(argv, prompt, *, env, **kwargs):
                return SimpleNamespace(returncode=0, stderr="fixture-warning", stdout="")

            monkeypatch.setattr(backends.process, "run", warned_without_session)
            with pytest.raises(ValueError):
                backends.run(*args, **{**kwargs, "context_dir": tmp_path / "warned-none"})

            def failed(argv, prompt, *, env, **kwargs):
                return SimpleNamespace(returncode=2, stderr="fixture-cli-down", stdout="")

            monkeypatch.setattr(backends.process, "run", failed)
            failed_result = backends.run(*args, **{**kwargs, "context_dir": tmp_path / "failed-attempt"})
            assert failed_result["ok"] is False and failed_result["errorCode"] == "worker_startup_failed"
            assert failed_result["exit_code"] == 2 and "fixture-cli-down" in failed_result["error"]

            def warned(argv, prompt, *, env, **kwargs):
                contents = Path(env[context.ENV]).read_text(encoding="utf-8")
                data = json.loads(contents)
                session = data["expectedSession"]
                with monkeypatch.context() as hook:
                    hook.setenv(context.ENV, env[context.ENV])
                    context.normalize({"hook_event_name": "SessionStart", "session_id": session,
                                       "cwd": str(workspace)}, runtime)
                row = {"type": "result", "subtype": "success", "result": "I am ready", "session_id": session}
                return SimpleNamespace(returncode=0, stderr="fixture-warning", stdout=json.dumps(row))

            monkeypatch.setattr(backends.process, "run", warned)
            warned_result = backends.run(*args, **{**kwargs, "context_dir": tmp_path / "warned-attempt"})
            assert warned_result["ok"] is True and "errorCode" not in warned_result
    assert len(calls) == 1
    assert "Read the orchard handbook." in " ".join(calls[0])

def test_ordinary_shell_workdir_is_a_host_decision_but_structured_write_is_scoped(tmp_path, monkeypatch):
    state, calls = str(tmp_path / "state"), []
    folder = tmp_path / "state/garden"
    (folder / "drafts").mkdir(parents=True)
    (folder / "details").mkdir()
    (folder / "questions").mkdir()
    (folder / "mission.md").write_text("# Garden\n", encoding="utf-8")
    data = {"phase": "work", "role": "dev-small", "backend": "codex", "cwd": str(tmp_path), "guard": ["guard"],
            "owner": {"session": "owner", "runtime": "codex", "state": state, "mission": "garden",
                      "files": ["assigned.txt"]}}
    monkeypatch.setattr(context, "read", lambda: data)
    monkeypatch.setattr(context, "project_denial", lambda p, d, **k: calls.append(p["tool_name"]) or "")
    shell = {"cwd": data["cwd"], "session_id": "native", "tool_name": "PowerShell", "tool_input": {"command": "build.cmd", "workdir": ".."}}
    edit = {**shell, "tool_name": "Write", "tool_input": {"file_path": "other.txt"}}
    assert context.denial(context.normalize(shell, "codex")) == "" and "outside the assigned files" in context.denial(context.normalize(edit, "codex"))
    shell["tool_input"]["command"] = "echo hi > other.txt"
    assert context.denial(context.normalize(shell, "codex"))
    shell["tool_input"]["command"] = "echo hi > assigned.txt"
    assert context.denial(context.normalize(shell, "codex")) == ""
    shell["tool_input"]["command"] = "build.cmd"
    edit["tool_input"]["file_path"] = "assigned.txt"
    assert context.denial(context.normalize(edit, "codex")) == "" and not calls
    assigned = "state/garden/drafts/q1.json"
    data["owner"]["files"] = [assigned, "state/garden/details/notes.md", "state/garden/details/x.json",
                              "state/garden/drafts/confirm-A.json"]
    for path in data["owner"]["files"]:
        edit["tool_input"]["file_path"] = path
        assert context.denial(context.normalize(edit, "codex")) == ""
    data["owner"]["files"] = [assigned]
    edit["tool_input"]["file_path"] = "state/garden/drafts/other.json"
    assert context.denial(context.normalize(edit, "codex"))
    data["owner"]["files"] = []
    edit["tool_input"]["file_path"] = assigned
    assert context.denial(context.normalize(edit, "codex"))
    protected = ["state/ACTIVE", "state/garden/mission.md", "state/garden/decisions.tsv", "state/garden/spec.md",
                 "state/garden/units.tsv", "state/garden/questions/q1.json", "state/garden/workers/job.json",
                 "state/garden/contracts/M1.json", "state/garden/briefs/M1.md", "state/garden/details/confirm-A.json",
                 "state/garden/details/history/x.json", "state/garden/details/dispatch-inspection-1.json",
                 "state/garden/ref/x.json", "state/other/drafts/q1.json"]
    data["owner"]["files"] = protected
    for path in protected:
        edit["tool_input"]["file_path"] = path
        assert context.denial(context.normalize(edit, "codex"))
    try:
        (folder / "drafts/q1.json").symlink_to(folder / "mission.md")
        data["owner"]["files"] = [assigned]
        edit["tool_input"]["file_path"] = assigned
        assert context.denial(context.normalize(edit, "codex"))
        (folder / "drafts/q1.json").unlink()
    except OSError:
        pass
    edit["tool_input"]["file_path"] = "state/garden/drafts/../mission.md"
    data["owner"]["files"] = ["state/garden/drafts/../mission.md"]
    assert context.denial(context.normalize(edit, "codex"))
    data["owner"]["files"] = ["assigned.txt"]
    data["owner"]["lease"] = True; context.project_lifecycle(data, "ChefWorkerPrepare"); context.project_lifecycle(data, "ChefWorkerFinalize")
    assert calls == ["ChefWorkerPrepare", "ChefWorkerFinalize"]
