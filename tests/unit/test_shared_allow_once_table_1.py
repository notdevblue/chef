import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from chef.guards import allow_once as broker
from chef.guards import mission
from chef.guards.contracts import Active
from tests.paths import PLUGIN_ROOT
from tests.support import scenario

from tests.unit.test_shared_allow_once import make_invocation, invocation, use, token

def test_shared_approval_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_each_participant_acknowledges_once_in_either_order', [{'first': first, 'second': second} for first, second in [('chef-mission', 'alpha'), ('alpha', 'chef-mission')]]),
        ('test_preserves_unconsumed_lines_exactly', [{}]),
        ('test_first_line_preserves_bom_on_remaining_document', [{}]),
        ('test_native_id_aliases', [{'key': key} for key in ['tool_use_id', 'tool_call_id', 'call_id']]),
        ('test_unsafe_identity_never_consumes', [{'case': case} for case in ['missing', 'conflict', 'empty', 'owner', 'agent', 'worker', 'runtime', 'active']]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('shared_approval_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    invocation = make_invocation(tmp_path)
                    if case_id == 'test_each_participant_acknowledges_once_in_either_order':
                        first = values['first']
                        second = values['second']
                        assert use(invocation, first)
                        assert token(invocation).read_bytes() == b""
                        assert use(invocation, second)
                        with pytest.raises(broker.SharedAllowOnceError, match="already consumed"):
                            use(invocation, first)
                        with pytest.raises(broker.SharedAllowOnceError, match="already consumed"):
                            use(invocation, second)
                    if case_id == 'test_preserves_unconsumed_lines_exactly':
                        command = invocation[2]["tool_input"]["command"].encode()
                        original = b"\xef\xbb\xbf  widget inspect\r\n\r\n" + command + b"\nwidget status  \r\n"
                        token(invocation).write_bytes(original)
                        assert use(invocation)
                        assert token(invocation).read_bytes() == original.replace(command + b"\n", b"", 1)
                    if case_id == 'test_first_line_preserves_bom_on_remaining_document':
                        command = invocation[2]["tool_input"]["command"].encode()
                        token(invocation).write_bytes(b"\xef\xbb\xbf" + command + b"\r\n widget inspect\r\n")
                        assert use(invocation)
                        assert token(invocation).read_bytes() == b"\xef\xbb\xbf widget inspect\r\n"
                    if case_id == 'test_native_id_aliases':
                        key = values['key']
                        payload = invocation[2]
                        payload[key] = payload.pop("tool_use_id")
                        assert use(invocation)
                    if case_id == 'test_unsafe_identity_never_consumes':
                        case = values['case']
                        payload = invocation[2]
                        before = token(invocation).read_bytes()
                        options = {}
                        if case == "missing":
                            payload.pop("tool_use_id")
                        elif case == "conflict":
                            payload["call_id"] = "different-id"
                        elif case == "empty":
                            payload["tool_use_id"] = ""
                        elif case == "owner":
                            payload["session_id"] = "another-owner"
                        elif case == "agent":
                            payload["agent_id"] = "child"
                        elif case == "worker":
                            payload["han_worker"] = True
                        elif case == "runtime":
                            payload["han_runtime"] = "grok"
                        else:
                            mission.write_active(invocation[0], invocation[1]._replace(opened_at="later"))
                        with pytest.raises(broker.SharedAllowOnceError):
                            use(invocation, **options)
                        assert token(invocation).read_bytes() == before

