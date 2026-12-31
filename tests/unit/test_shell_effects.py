import ntpath
import os

import pytest

from chef.guards import commands, effects, questions


@pytest.mark.parametrize('command,tool', [
    ('runner test ./artifact --flag 2>&1 | head -n 2', 'Bash'),
])
def test_cli_arguments_are_not_writes(command, tool, tmp_path):
    result = effects.analyze_shell(command, tool, tmp_path)
    assert len(result.scopes) == 2
    assert not result.writes
    assert 'test' not in result.explicit_paths


@pytest.mark.parametrize('command', [
    'runner test > Protected/out.txt',
])
def test_explicit_output_is_a_write(command, tmp_path, monkeypatch):
    result = effects.analyze_shell(command, 'PowerShell', tmp_path)
    assert str(tmp_path / 'Protected/out.txt') in result.writes
    posix = effects.analyze_shell
    rooted = (lambda path: path) if os.name != 'nt' else (
        lambda path: ntpath.splitdrive(str(tmp_path))[0] + path.replace('/', '\\')
    )
    assert posix('echo hi > /tmp/out.txt', 'Bash', tmp_path).writes == (rooted('/tmp/out.txt'),)
    assert posix('echo hi > /dev/null', 'Bash', tmp_path).writes == ()
    assert posix('echo hi 2>/dev/null', 'Bash', tmp_path).writes == ()
    assert posix('echo hi 2>&1', 'Bash', tmp_path).writes == ()
    assert posix('echo "a > b"', 'Bash', tmp_path).writes == ()
    assert posix('echo hi 2>NUL', 'Bash', tmp_path).writes == ()
    assert posix('echo hi > rel.txt', 'Bash', tmp_path).writes == (str(tmp_path / 'rel.txt'),)
    assert posix('echo hi > /tmp/project/dev/null', 'Bash', tmp_path).writes == (rooted('/tmp/project/dev/null'),)
    sed = posix('sed -i s/a/b/ a.cs', 'Bash', tmp_path).writes
    assert sed == (str(tmp_path / 'a.cs'),)
    if os.name != 'nt':
        assert posix('echo hi > /d/Projects/garden/notes.txt', 'Bash', tmp_path).writes == (
            '/d/Projects/garden/notes.txt',
        )
        monkeypatch.setattr(questions.os, 'name', 'nt')
        monkeypatch.setattr(questions.os, 'path', ntpath)
    garden = r'D:\Projects\garden'
    drive = posix('echo hi > /d/Projects/garden/notes.txt', 'Bash', garden).writes
    assert drive == posix('echo hi > /D/Projects/garden/notes.txt', 'Bash', garden).writes
    assert drive == (r'D:\Projects\garden\notes.txt',)
    assert posix(r'echo hi > /d/Projects\garden/notes.txt', 'Bash', garden).writes == drive
    assert posix('cd /d/Projects/garden && echo hi > notes.txt', 'Bash', r'D:\Other').writes == drive
    assert posix('echo hi > notes.txt', 'Bash', garden).writes == drive
    assert posix('sed -i s/a/b/ a.cs', 'Bash', garden).writes == (r'D:\Projects\garden\a.cs',)
    assert posix('cd /d/Projects/garden 2>/dev/null; pwd', 'Bash', garden).writes == ()
    assert posix('echo hi 2>NUL', 'Bash', garden).writes == ()


@pytest.mark.parametrize('command', [
    'runner test || publish', 'runner test | $stage',
])
def test_nonliteral_input_is_not_a_literal_pipeline(command, tmp_path):
    assert effects.analyze_shell(command, 'PowerShell', tmp_path).scopes is None


@pytest.mark.parametrize('args,kind', [
    (['grep', '-e', 'resolve'], 'read'),
    (['resolve', '-n', '-c123', 'sample'], 'preview'),
    (['print', '-oresult.txt'], 'write'),
    (['future-operation'], 'unknown'),
])
def test_perforce_effect_does_not_confer_authority(args, kind):
    assert commands.classify_p4(args[0], args[1:]) == kind
