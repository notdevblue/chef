"""Pasted Chef commands follow the shell that will run them."""

import os
import shlex
import shutil
import subprocess
import sys

from chef.guards import argv
from chef.guards.commands import tokens
from chef.workers.dispatch import command, invocation


def test_pasted_commands_follow_the_host_shell(monkeypatch):
    original = argv.os.name
    spaced = [r"C:\Program Files\Python\python.exe", r"C:\chef\chef_cli.py", "dispatch", "U1", "--role", "researcher", "--retry"]
    monkeypatch.setattr(argv.os, "name", "nt")
    powershell, native = argv.render(spaced, "grok"), argv.render(spaced, "")
    claude, forced_bash = argv.render(spaced, "claude"), argv.render(spaced, "grok", shell="Bash")
    monkeypatch.setattr(argv.os, "name", "posix")
    posix = argv.render(spaced, "grok")
    assert powershell == native and powershell.startswith("& ") and tokens(powershell) == spaced
    assert tokens(claude) == spaced and tokens(posix) == spaced and tokens(forced_bash) == spaced
    assert not claude.startswith("&") and not posix.startswith("&") and not forced_bash.startswith("&")
    monkeypatch.setattr(argv.os, "name", original)
    legacy = ["chef", "dispatch"]
    assert argv.render(legacy) == (subprocess.list2cmdline(legacy) if original == "nt" else shlex.join(legacy))
    monkeypatch.setattr(argv.os, "name", "nt")
    pasted = {runtime: command(["dispatch", "U1", "--role", "researcher", "--retry"], runtime) for runtime in ("grok", "claude")}
    monkeypatch.setattr(argv.os, "name", original)
    assert invocation(pasted["grok"], "PowerShell") == ["U1", "--role", "researcher", "--retry"]
    assert invocation(pasted["claude"], "Bash") == ["U1", "--role", "researcher", "--retry"]
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        return
    probe = argv.render([sys.executable, "-c", "print(1)"], shell="PowerShell")
    done = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", probe], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and done.stdout.strip() == "1", done.stderr
    quoted = argv.render([r"C:\Program Files\Python\python.exe", "-c", "print(1)"], shell="PowerShell")
    script = "$e=$null; $t=$null; [void][System.Management.Automation.Language.Parser]::ParseInput($env:CHEF_PROBE, [ref]$t, [ref]$e); if ($e) { exit 1 }"
    parsed = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=30, env={**os.environ, "CHEF_PROBE": quoted})
    assert parsed.returncode == 0, parsed.stderr
