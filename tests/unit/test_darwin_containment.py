"""Darwin libproc ABI and fail-closed process-group observations."""

import ctypes
from types import SimpleNamespace

import pytest

from chef.infrastructure import cli_containment as containment

from tests.support import scenario

def test_darwin_observation_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_darwin_bsd_info_matches_public_abi_layout', [{}]),
        ('test_darwin_identity_uses_microseconds_and_validates_returned_pid', [{}]),
        ('test_darwin_short_read_and_native_load_failure_are_unknown', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('darwin_observation_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    if case_id == 'test_darwin_bsd_info_matches_public_abi_layout':
                        assert ctypes.sizeof(containment._DarwinBSDInfo) == 136
                        assert containment._DarwinBSDInfo.group.offset == 100
                        assert containment._DarwinBSDInfo.start_seconds.offset == 120
                        assert containment._DarwinBSDInfo.start_microseconds.offset == 128
                    if case_id == 'test_darwin_identity_uses_microseconds_and_validates_returned_pid':
                        expected = [23]

                        def information(pid, flavor, argument, pointer, size):
                            assert (pid, flavor, argument, size) == (23, 3, 0, 136)
                            value = ctypes.cast(pointer, ctypes.POINTER(containment._DarwinBSDInfo)).contents
                            value.prefix[3], value.prefix[1], value.group = expected[0], 2, 23
                            value.start_seconds, value.start_microseconds = 1700000000, 123456
                            return size

                        monkeypatch.setattr(containment, '_darwin_library', lambda: SimpleNamespace(proc_pidinfo=information))
                        monkeypatch.setattr(containment, 'sys', SimpleNamespace(platform='darwin'))
                        assert containment.process_start(23) == 'darwin:1700000000:123456'
                        monkeypatch.setattr(containment, '_darwin_kinfo_for_pid', lambda pid: None)
                        expected[0] = 24
                        assert containment.process_start(23) is None
                    if case_id == 'test_darwin_short_read_and_native_load_failure_are_unknown':
                        monkeypatch.setattr(containment, '_darwin_library', lambda: SimpleNamespace(proc_pidinfo=lambda *args: 1))
                        assert containment._darwin_process_info(23) is None

                        def unavailable():
                            raise OSError('synthetic unavailable libproc')

                        monkeypatch.setattr(containment, '_darwin_libc', unavailable)
                        monkeypatch.setattr(containment, '_darwin_library', unavailable)
                        assert containment._darwin_process_info(23) is None
                        assert containment.darwin_group_terminated(23) is False

