"""Native discovery uses bounded processes and plugin-scoped metadata."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from chef.infrastructure import cli_process, native_inventory as native
from chef.workers import process as worker_process

def _alive(pid):
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            status = ctypes.c_ulong()
            assert kernel.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(status))
            return status.value == 259
        finally:
            kernel.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A killed descendant can remain a zombie until its external reaper runs.
    stat = Path("/proc") / str(pid) / "stat"
    return not stat.exists() or stat.read_text().split()[2] != "Z"

@pytest.mark.parametrize("parent_exits", [False])
def test_deadline_or_early_exit_cleans_owned_descendant_holding_pipes(tmp_path, parent_exits):
    marker = tmp_path / "child.pid"
    child = "import time; time.sleep(30)"
    program = ("import pathlib,subprocess,sys,time; "
               "p=subprocess.Popen([sys.executable,'-c',sys.argv[2]]); "
               "pathlib.Path(sys.argv[1]).write_text(str(p.pid)); "
               + ("sys.exit(0)" if parent_exits else "time.sleep(30)"))
    before = time.monotonic()
    argv = [sys.executable, "-c", program, str(marker), child]
    if parent_exits:
        assert native.run(argv, cwd=tmp_path, timeout=3).returncode == 0
    else:
        with pytest.raises(subprocess.TimeoutExpired):
            native.run(argv, cwd=tmp_path, timeout=1)
    assert time.monotonic() - before < 8
    assert marker.is_file()
    assert not _alive(int(marker.read_text()))

def test_timeout_never_terminates_an_independent_process(tmp_path):
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            native.run([sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path, timeout=0.1)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait(timeout=5)

from tests.support import scenario

def test_native_inventory_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_worker_compatibility_path_is_the_shared_process_engine', [{}]),
        ('test_native_inventory_uses_runtime_specific_literal_argv', [{}]),
        ('test_inventory_errors_are_not_usable_records', [{'runtime': runtime} for runtime in ['claude', 'codex', 'grok']]),
        ('test_temporary_inventory_failures_have_typed_retry_metadata', [{'error': error, 'reason': reason} for error, reason in [(subprocess.TimeoutExpired('fixture', 1), 'native-inventory-timeout'), (OSError('fixture'), 'native-inventory-process-failed'), (RuntimeError('fixture'), 'native-inventory-process-failed')]]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('native_inventory_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    if case_id == 'test_worker_compatibility_path_is_the_shared_process_engine':
                        assert worker_process is cli_process
                    if case_id == 'test_native_inventory_uses_runtime_specific_literal_argv':
                        calls = []
                        monkeypatch.setattr(native.shutil, "which", lambda name, **_: "/bin/" + name)

                        def run(argv, **kwargs):
                            calls.append((argv, kwargs))
                            return subprocess.CompletedProcess(argv, 0, '{"plugins": []}', "")

                        monkeypatch.setattr(native, "run", run)
                        assert native.native_json("codex", tmp_path, timeout=7) == {"plugins": []}
                        assert native.native_json("grok", tmp_path) == {"plugins": []}
                        assert calls[0][0] == ["/bin/codex", "plugin", "list", "--json"]
                        assert calls[0][1]["timeout"] == 7
                        assert calls[1][0] == ["/bin/grok", "inspect", "--json"]
                    if case_id == 'test_inventory_errors_are_not_usable_records':
                        runtime = values['runtime']
                        monkeypatch.setattr(native.shutil, "which", lambda *args, **kwargs: sys.executable)
                        monkeypatch.setattr(native, "run", lambda argv, **kwargs: subprocess.CompletedProcess(argv, 3, "", "failed"))
                        with pytest.raises(ValueError, match="Cannot inspect"):
                            native.native_json(runtime, tmp_path)
                        monkeypatch.setattr(native, "run", lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, "not json", ""))
                        with pytest.raises(ValueError, match="Invalid"):
                            native.native_json(runtime, tmp_path)
                    if case_id == 'test_temporary_inventory_failures_have_typed_retry_metadata':
                        error = values['error']
                        reason = values['reason']
                        calls = []
                        monkeypatch.setattr(native.shutil, "which", lambda *args, **kwargs: sys.executable)

                        def fail(argv, **kwargs):
                            calls.append(argv)
                            raise error

                        monkeypatch.setattr(native, "run", fail)
                        with pytest.raises(native.InventoryError) as caught:
                            native.native_json("codex", tmp_path)
                        assert caught.value.reason == reason and caught.value.retryable is True
                        assert caught.value.runtime == "codex" and caught.value.__cause__ is error
                        assert len(calls) == 1

