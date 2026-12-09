"""Service boundaries reject conflicts before a worker starts."""
import json

import pytest

from chef.cli import doctor
from chef.guards import subagents
from chef.infrastructure import user_config
from chef.workers import config_cli, dispatch, policy, role_settings, routing
from chef.workers.store import Store


def test_explicit_runtime_only_checks_the_selected_role():
    settings = {"roleRouting": {"dev-small": {"runtime": "codex"},
                                "dev-medium": {"runtime": "claude"}}}
    actual = policy.resolve({"mode": "codex"}, settings, owner_runtime="claude", role="dev-small",
                            global_workers={})
    assert actual["allowedRuntimes"] == ["codex"]
    with pytest.raises(ValueError, match="mode conflicts with workers.roleRouting"):
        policy.resolve({"mode": "claude"}, settings, owner_runtime="claude", role="dev-small",
                       global_workers={})


@pytest.fixture
def preferences(tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr(policy.user_config, "path", lambda: path)

    def write(workers):
        path.write_text(json.dumps({"workers": workers}), encoding="utf-8")

    return write


def test_default_policy_keeps_every_service_available(preferences):
    result = policy.resolve({}, {}, owner_runtime="codex", role="dev-medium")
    assert result["allowedRuntimes"] == list(policy.RUNTIMES)


def test_role_pin_limits_only_that_role(preferences):
    preferences({"roleRouting": {"dev-medium": {"runtime": "claude"}}})
    assert policy.resolve({}, {}, owner_runtime="codex", role="dev-medium")["allowedRuntimes"] == ["claude"]
    assert policy.resolve({}, {}, owner_runtime="codex", role="researcher")["allowedRuntimes"] == list(policy.RUNTIMES)


def test_mode_conflicts_with_the_allowed_services(preferences):
    preferences({"runtimes": ["claude"]})
    with pytest.raises(ValueError, match="mode conflicts"):
        policy.resolve({"mode": "codex"}, {}, owner_runtime="codex", role="dev-medium")


def _blank_roles():
    return {role: {runtime: {"model": "m", "effort": "low"}
                   for runtime in role_settings.RUNTIMES} for role in role_settings.ROLES}


def _prepared(role="dev-small", **overrides):
    roles = _blank_roles()
    for runtime, fields in overrides.items():
        roles[role][runtime].update(fields)
    return [("global", {"roles": roles})]


def _policy(prepared, request=None, settings=None, role="dev-small"):
    resolved = policy.resolve(request or {}, settings or {}, owner_runtime="claude", role=role,
                              global_workers=prepared[0][1])
    return role_settings.enabled_policy(resolved, role, prepared, "initial")


def _service(runtime, role_priority=100, *, available=True, profile=None, account_priority=100):
    row = {"runtime": runtime, "available": available, "roles": ["dev-small"], "tools": [],
           "rolePriority": role_priority}
    if profile:
        row.update(profile=profile, priority=account_priority, accountKey=profile)
    if not available:
        row.update(unavailableReason="observed account rate-limit backoff", retryAfter=40)
    return row


def test_omitted_keys_keep_one_tier_and_every_runtime():
    prepared = _prepared()
    table = {runtime: role_settings.resolve(runtime, "dev-small", prepared=prepared)
             for runtime in role_settings.RUNTIMES}
    assert all(row["enabled"] is True and row["priority"] == 100 for row in table.values())
    assert all(row["sources"]["enabled"] == "default" and row["sources"]["priority"] == "default"
               for row in table.values())
    constrained, _ = _policy(prepared)
    assert constrained["allowedRuntimes"] == list(policy.RUNTIMES)
    plain = [{key: value for key, value in row.items() if key != "rolePriority"}
             for row in (_service(runtime) for runtime in role_settings.RUNTIMES)]
    marked = [_service(runtime) for runtime in role_settings.RUNTIMES]
    assert routing.select(plain, role="dev-small")["runtime"] == routing.select(marked, role="dev-small")["runtime"]


def test_disabled_runtimes_drop_out_without_changing_other_roles():
    prepared = _prepared(claude={"enabled": False}, codex={"enabled": False})
    constrained, table = _policy(prepared)
    assert constrained["allowedRuntimes"] == ["grok"]
    assert table["claude"]["enabled"] is False and table["grok"]["priority"] == 100
    researcher, _ = _policy(prepared, role="researcher")
    assert researcher["allowedRuntimes"] == list(policy.RUNTIMES)


def test_preference_values_use_profile_priority_codes():
    for value in (True, 1.5, -1, 1000001, "10"):
        with pytest.raises(role_settings.RoutingError) as caught:
            role_settings.validate_role("grok", {"model": "m", "effort": "low", "priority": value}, "row")
        assert caught.value.code == "routing_invalid"
    for value in (0, 1000000):
        role_settings.validate_role("grok", {"model": "m", "effort": "low", "priority": value}, "row")
    with pytest.raises(role_settings.RoutingError) as caught:
        role_settings.validate_role("grok", {"model": "m", "effort": "low", "enabled": "false"}, "row")
    assert caught.value.code == "routing_invalid"


def test_disabled_pin_or_mode_conflicts_and_an_enabled_pin_ignores_priority():
    with pytest.raises(role_settings.RoutingError) as caught:
        _policy(_prepared(**{runtime: {"enabled": False} for runtime in role_settings.RUNTIMES}))
    assert caught.value.code == "routing_invalid"
    with pytest.raises(role_settings.RoutingError) as caught:
        _policy(_prepared(codex={"enabled": False}), settings={"roleRouting": {"dev-small": {"runtime": "codex"}}})
    assert caught.value.code == "routing_conflict"
    with pytest.raises(role_settings.RoutingError) as caught:
        _policy(_prepared(claude={"enabled": False}), request={"mode": "claude"})
    assert caught.value.code == "routing_conflict"
    constrained, _ = _policy(_prepared(grok={"priority": 10}),
                             settings={"roleRouting": {"dev-small": {"runtime": "codex"}}})
    assert constrained["allowedRuntimes"] == ["codex"]


def test_smaller_role_priority_wins_until_that_tier_is_unavailable():
    chosen = routing.select([_service("claude", 100), _service("grok", 10), _service("codex", 100)],
                            role="dev-small")
    assert chosen["runtime"] == "grok"
    fallen = routing.select([
        _service("grok", 10, available=False), _service("codex", 100), _service("claude", 1, available=False),
    ], role="dev-small")
    assert fallen["runtime"] == "codex"
    continued = routing.select(
        [_service("grok", 10, profile="grok"), _service("codex", 100, profile="codex")],
        role="dev-small", previous={"runtime": "codex", "profile": "codex", "accountKey": "codex"})
    assert continued["runtime"] == "codex" and continued["fresh"] is False


def test_route_keeps_account_priority_beside_role_priority(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path / "workers")
    request = {"project": str(tmp_path), "mission": "m", "unit": "U", "role": "dev-small",
               "inputDigest": "digest", "ownerRuntime": "claude", "ownerSession": "owner"}
    job = store.reserve(request, [
        _service("grok", 10, profile="later", account_priority=7),
        _service("grok", 10, profile="sooner", account_priority=3),
    ])
    assert job["route"]["profile"] == "sooner"
    assert job["route"]["priority"] == 3 and job["route"]["rolePriority"] == 10
    with pytest.raises(role_settings.RoutingError) as caught:
        store.reserve({**request, "unit": "limited"}, [_service(runtime, available=False)
                                                       for runtime in role_settings.RUNTIMES])
    assert caught.value.code == "rate_limited" and caught.value.retry_after == 40
    expiries = [store.note_rate_limit(runtime, {"errorCode": "rate_limited"})["retryAfter"]
                for runtime in ("claude", "grok")]
    missing = {"runtime": "codex", "available": False, "roles": ["dev-small"], "tools": [],
               "error": "codex CLI is not on PATH", "rolePriority": 100}
    with pytest.raises(role_settings.RoutingError) as mixed:
        store.reserve({**request, "unit": "mixed"}, [_service("claude"), _service("grok"), missing])
    assert mixed.value.code == "rate_limited" and mixed.value.retry_after == min(expiries)
    assert mixed.value.unavailable == [{"runtime": "codex", "reason": "codex CLI is not on PATH"}]
    expiries.append(store.note_rate_limit("codex", {"errorCode": "rate_limited"})["retryAfter"])
    with pytest.raises(role_settings.RoutingError) as health_limited:
        store.reserve({**request, "unit": "health"}, [_service(runtime) for runtime in role_settings.RUNTIMES])
    assert health_limited.value.code == "rate_limited" and health_limited.value.retry_after == min(expiries)
    assert health_limited.value.unavailable is None
    profile_at = store.note_rate_limit("grok", {"errorCode": "rate_limited"}, profile="grove")["retryAfter"]
    with pytest.raises(role_settings.RoutingError) as profiled:
        store.reserve({**request, "unit": "profiled"}, [_service("grok", profile="grove")])
    assert profiled.value.code == "rate_limited" and profiled.value.retry_after == profile_at

    def deny(_argv):
        raise role_settings.RoutingError("rate_limited", min(expiries), mixed.value.unavailable)

    monkeypatch.setattr(dispatch, "execute", deny)
    assert dispatch.main(["U9", "--role", "dev-small"]) == 1
    reported = json.loads(capsys.readouterr().out)
    assert reported["errorCode"] == "rate_limited" and reported["retryAfter"] == min(expiries)
    assert reported["unavailable"][0]["runtime"] == "codex"


def test_local_layer_overrides_one_key_and_a_lower_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "config.json")
    config = role_settings.initial_config()
    config["workers"]["roles"]["dev-small"]["claude"]["stages"] = {"followup": {"priority": 10}}
    user_config.path().write_text(json.dumps(config), encoding="utf-8")
    folder = tmp_path / "project"
    folder.mkdir()
    adapter = folder / "adapter.json"
    local = folder / "local.json"
    adapter.write_text(json.dumps({"workers": {"roles": {"dev-small": {"claude": {"priority": 50}}}}}), encoding="utf-8")
    local.write_text(json.dumps({"workers": {"roles": {"dev-small": {
        "claude": {"enabled": False}, "grok": {"priority": 10}}}}}), encoding="utf-8")
    prepared = role_settings.layers(str(folder), runtime="claude", adapter_path=str(adapter))
    claude = role_settings.resolve("claude", "dev-small", stage="followup", prepared=prepared)
    grok = role_settings.resolve("grok", "dev-small", prepared=prepared)
    codex = role_settings.resolve("codex", "dev-small", prepared=prepared)
    assert claude["priority"] == 50 and claude["sources"]["priority"] == str(adapter)
    assert claude["enabled"] is False and claude["sources"]["enabled"] == str(local)
    assert claude["sources"]["model"] == str(user_config.path())
    assert grok["priority"] == 10 and grok["sources"]["priority"] == str(local)
    assert codex["sources"]["model"] == str(user_config.path()) and codex["sources"]["priority"] == "default"
    with pytest.raises(ValueError, match="only in"):
        role_settings.layers(str(folder), {"roles": {}}, runtime="claude", adapter_path=str(adapter))
    adapter.write_text(json.dumps({"workers": {"roles": {"dev-small": {"claude": {"model": "other"}}}}}), encoding="utf-8")
    with pytest.raises(role_settings.RoutingError) as caught:
        role_settings.layers(str(folder), runtime="claude", adapter_path=str(adapter))
    assert caught.value.code == "routing_invalid"


def test_config_show_and_doctor_use_effective_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "config.json")
    config = role_settings.initial_config()
    for runtime in ("claude", "codex"):
        config["workers"]["roles"]["dev-small"][runtime]["enabled"] = False
    user_config.path().write_text(json.dumps(config), encoding="utf-8")
    shown = config_cli.inspect("claude", "dev-small")["roles"]["claude"]["dev-small"]
    assert shown["enabled"] is False and shown["priority"] == 100
    assert shown["sources"]["enabled"] == str(user_config.path())
    assert shown["sources"]["priority"] == "default"
    report = doctor.Report()
    doctor.check_worker_roles(report, "sample", {}, [str(tmp_path)], "claude")
    assert [row["level"] for row in report.rows if row["area"] == "worker-roles"].count("FAIL") == 0
    config["workers"]["roles"]["dev-small"]["grok"]["priority"] = True
    user_config.path().write_text(json.dumps(config), encoding="utf-8")
    invalid = doctor.Report()
    doctor.check_worker_roles(invalid, "sample", {}, [str(tmp_path)], "claude")
    assert [row["level"] for row in invalid.rows if row["area"] == "worker-roles"].count("FAIL") == 1


def test_native_spawn_refuses_a_disabled_host_only(tmp_path, monkeypatch):
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "config.json")
    config = role_settings.initial_config()
    config["workers"]["roles"]["dev-small"]["claude"]["enabled"] = False
    config["workers"]["roles"]["dev-small"]["grok"]["priority"] = 10
    user_config.path().write_text(json.dumps(config), encoding="utf-8")

    def spawn(runtime, name):
        tool = {"claude": "Agent", "codex": "spawn_agent", "grok": "spawn_subagent"}[runtime]
        key = "agent_type" if runtime == "codex" else "subagent_type"
        return subagents.decide({"cwd": str(tmp_path), "han_runtime": runtime, "tool_name": tool,
                                 "tool_input": {key: name}})

    assert spawn("claude", "chef:dev-small").deny == "runtime_disabled"
    assert spawn("claude", "chef:dev-small-long").deny == "runtime_disabled"
    assert spawn("claude", "chef:researcher").deny == ""
    assert spawn("grok", "chef:dev-small").deny == ""
    assert spawn("codex", "general-purpose").deny == ""
