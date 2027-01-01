"""Resolve validated project configuration for commands and services."""

import os

from chef.guards import adapters as mission_guard
from chef.infrastructure.errors import UsageError


def read_adapter(adapter_path, runtime="claude", project=None):
    """Load one adapter for a workspace. Slot `{slot}` fields expand from that workspace binding."""
    problems = []
    try:
        adapter = mission_guard.load_adapter(adapter_path, problems, runtime=runtime, project=project)
    except mission_guard.GuardOff as e:
        raise UsageError(str(e), code=getattr(e, "code", None)) from e
    if problems:
        raise UsageError("; ".join(problems))
    return adapter


def read_workspace(project, runtime="claude"):
    """Locate and load the adapter for this workspace, keeping any slot binding."""
    located = locate(project, runtime)
    return located, read_adapter(located.adapter_path, runtime, project=located.project)


def locate(project_arg, runtime="claude"):
    saved = os.environ.get("CLAUDE_PROJECT_DIR")
    if project_arg:
        os.environ.pop("CLAUDE_PROJECT_DIR", None)
    try:
        located = mission_guard.find_adapter(
            {"cwd": os.path.abspath(project_arg or os.getcwd()), "han_runtime": runtime}
        )
    except mission_guard.GuardOff as e:
        raise UsageError(str(e))
    except mission_guard.AdapterNotFound as e:
        raise UsageError(str(e)) from e
    finally:
        if saved is not None:
            os.environ["CLAUDE_PROJECT_DIR"] = saved
    return located
