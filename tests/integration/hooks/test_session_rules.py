"""The first session load creates the shared global file; other events do not."""
from chef.workers import context
from chef.runtimes import session as session_rules


def _raise(*_args, **_kwargs):
    raise RuntimeError("hook failed")


def test_worker_hook_failure_is_not_a_successful_session(monkeypatch, capsys):
    monkeypatch.setenv(context.ENV, "fixture")
    monkeypatch.setattr(session_rules, "read_payload", lambda: {})
    monkeypatch.setattr(session_rules, "decide", _raise)
    assert session_rules.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err


def test_ordinary_hook_failure_still_continues(monkeypatch, capsys):
    monkeypatch.delenv(context.ENV, raising=False)
    monkeypatch.setattr(session_rules, "read_payload", lambda: {})
    monkeypatch.setattr(session_rules, "decide", _raise)
    assert session_rules.main() == 0
    assert capsys.readouterr().out

