"""The first session load creates the shared global file; other events do not."""
import pytest

from chef.infrastructure import user_config
from chef.runtimes import session as session_rules


SUBAGENT = {"hook_event_name": "SubagentStart", "agent_id": "a1"}


@pytest.mark.parametrize("runtime", ["claude", "codex", "grok"])
def test_first_session_load_initializes_the_shared_global_file(tmp_path, monkeypatch, runtime):
    path = tmp_path / "shared/config.json"
    monkeypatch.setattr(user_config, "path", lambda: path)
    monkeypatch.delenv("CLAUDE_ENV_FILE", raising=False)
    assert session_rules.decide(SUBAGENT, runtime) == {}
    assert not path.exists()
    assert session_rules.decide({"hook_event_name": "SessionStart"}, runtime) == {}
    assert user_config.read()["configVersion"] == user_config.CONFIG_VERSION
    roles = user_config.read()["workers"]["roles"]
    assert len(roles) == 6 and all(set(entries) == {"claude", "codex", "grok"} for entries in roles.values())
