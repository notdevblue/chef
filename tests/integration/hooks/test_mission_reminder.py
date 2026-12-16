"""Mission rules survive compaction, and native role spawns keep their configured model."""
import json

import pytest

from chef.guards import subagent_models, subagents
from chef.infrastructure import user_config
from chef.runtimes import mission_reminder
from chef.runtimes import session as session_rules
from chef.workers import context, role_settings
from tests.paths import REPO_ROOT
from tests.support import isolate

PLUGIN = REPO_ROOT / "plugins/chef"
RUNTIME_SKILLS = (
    ("skills/mission/SKILL.md", "claude"),
    ("codex/skills/chef-mission/SKILL.md", "codex"),
    ("grok/skills/chef-mission/SKILL.md", "grok"),
    ("hermes/skills/mission/SKILL.md", "hermes"),
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    monkeypatch.delenv(context.ENV, raising=False)
    monkeypatch.delenv("CHEF_HERMES_WORKER", raising=False)
    monkeypatch.delenv("CLAUDE_ENV_FILE", raising=False)
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "config.json")
    root = tmp_path / "project"
    (root / ".claude/orchestrator").mkdir(parents=True)
    (root / ".claude/orchestrator/adapter.json").write_text(
        json.dumps({"schema": 1, "paths": {"stateDir": "state"}}), encoding="utf-8")
    (root / "state").mkdir()
    return root


def start(root, source="compact", session="s1"):
    payload = {"hook_event_name": "SessionStart", "cwd": str(root), "source": source, "session_id": session}
    output = session_rules.decide(payload, "claude")
    return output.get("hookSpecificOutput", {}).get("additionalContext", "")


def test_every_runtime_skill_carries_the_same_rules():
    for relative, runtime in RUNTIME_SKILLS:
        text = (PLUGIN / relative).read_text(encoding="utf-8")
        heading, rules = mission_reminder.RULES_HEADING, mission_reminder.rules_markdown(runtime)
        assert text.endswith(f"{heading}\n\n{rules}\n"), relative
        assert ("passes the configured model" in text) == (runtime == "claude"), relative
        assert "Use direct work for small" not in text, relative


def test_compaction_restores_rules_for_an_active_mission(project):
    (project / "state/ACTIVE").write_text('{"id":"20261216-sample","session":"s1"}', encoding="utf-8")
    text = start(project)
    assert "`20261216-sample` is ACTIVE" in text and "This session owns it" in text
    assert "run `mission context` before anything else" in text
    assert mission_reminder.rules_markdown() in text


def test_another_owner_is_named_and_startup_skips_the_restore_line(project):
    (project / "state/ACTIVE").write_text('{"id":"m2","session":"other"}', encoding="utf-8")
    text = start(project, source="startup")
    assert "Another session id holds it" in text
    assert "before anything else" not in text


def test_no_active_mission_or_a_worker_adds_nothing(project, monkeypatch):
    assert "ACTIVE" not in start(project)
    (project / "state/ACTIVE").write_text('{"id":"m3","session":"s1"}', encoding="utf-8")
    monkeypatch.setenv(context.ENV, "fixture")  # only the reminder is checked; decide() validates the file
    payload = {"hook_event_name": "SessionStart", "cwd": str(project), "source": "compact"}
    assert session_rules.mission_context(payload, "claude", []) == ""


def test_a_broken_adapter_never_blocks_the_session(project):
    (project / ".claude/orchestrator/adapter.json").write_text("{", encoding="utf-8")
    output = session_rules.decide({"hook_event_name": "SessionStart", "cwd": str(project)}, "claude")
    assert "ACTIVE" not in output.get("hookSpecificOutput", {}).get("additionalContext", "")


def spawn(root, name, model=None, tool="Agent", as_text=False):
    tool_input = {"subagent_type": name}
    if model:
        tool_input["model"] = model
    if as_text:
        tool_input = json.dumps(tool_input)
    return subagents.decide({"cwd": str(root), "han_runtime": "claude", "tool_name": tool,
                             "tool_input": tool_input})


def test_native_role_without_its_configured_model_is_refused(project):
    user_config.path().write_text(json.dumps(role_settings.initial_config()), encoding="utf-8")
    refused = spawn(project, "chef:researcher")
    assert refused.code == "model_mismatch" and 'model: "sonnet"' in refused.deny
    assert spawn(project, "chef:researcher", "opus").code == "model_mismatch"
    assert spawn(project, "chef:researcher", "sonnet").deny == ""
    # A review stage may use a lighter model, so any configured stage is accepted.
    assert spawn(project, "chef:code-reviewer", "opus").deny == ""
    assert spawn(project, "chef:code-reviewer", "sonnet").deny == ""
    assert spawn(project, "chef:code-reviewer", "haiku").code == "model_mismatch"
    assert spawn(project, "general-purpose").deny == ""


def test_inherit_and_unsupported_models(project):
    config = role_settings.initial_config()
    config["workers"]["roles"]["researcher"]["claude"]["model"] = "inherit"
    config["workers"]["roles"]["verifier"]["claude"]["model"] = "sample-model"
    user_config.path().write_text(json.dumps(config), encoding="utf-8")
    assert spawn(project, "chef:researcher").deny == ""
    unsupported = spawn(project, "chef:verifier", "sonnet")
    assert unsupported.code == "model_mismatch" and "dispatch" in unsupported.deny


def test_text_input_long_variants_and_task_tool_use_the_same_rule(project):
    user_config.path().write_text(json.dumps(role_settings.initial_config()), encoding="utf-8")
    assert spawn(project, "chef:researcher", "sonnet", as_text=True).deny == ""
    assert spawn(project, "chef:researcher", as_text=True).code == "model_mismatch"
    assert spawn(project, "chef:dev-medium-long").code == "model_mismatch"
    assert spawn(project, "chef:dev-medium-long", "sonnet").deny == ""
    assert spawn(project, "chef:verifier", tool="Task").code == "model_mismatch"


def test_a_broken_global_config_never_blocks_a_spawn(project):
    user_config.path().write_text("{", encoding="utf-8")
    payload = {"cwd": str(project), "han_runtime": "claude", "tool_name": "Agent",
               "tool_input": {"subagent_type": "chef:researcher"}}
    assert subagent_models.model_denial(payload, None) is None


def test_model_family_reads_ids_and_aliases():
    for value, family in (
        ("claude-sonnet-5-5[1m]", "sonnet"), ("sonnet[1m]", "sonnet"), ("claude-3-5-haiku", "haiku"),
        ("opus", "opus"), ("claude-fable-5-2", "fable"), ("inherit", ""), ("gpt-6", ""), (None, ""),
    ):
        assert subagent_models.model_family(value) == family, value
