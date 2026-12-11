"""Worker results fail closed without treating an error event as success."""
import json
import subprocess

import pytest
from chef.runtimes.hermes import claude


def test_stream_errors_are_not_a_successful_worker_result():
    events = [
        {"type": "result", "subtype": "error_during_execution", "is_error": True},
        {"type": "assistant", "message": "partial"},
        {"type": "result", "subtype": "success", "is_error": True},
    ]
    for event in events:
        result = claude.parse_result(subprocess.CompletedProcess([], 0, json.dumps(event), ""), "researcher")
        assert not result["ok"] and result["error"]


def test_role_override_cannot_inject_instructions():
    assert claude.role_config("researcher", {"researcher": {"model": "fictional-model", "effort": "high"}})["model"] == "fictional-model"
    for override in ({"instructions": "other"}, {"effort": "invalid"}, {"model": "a\nb"}):
        with pytest.raises(ValueError):
            claude.role_config("researcher", {"researcher": override})

