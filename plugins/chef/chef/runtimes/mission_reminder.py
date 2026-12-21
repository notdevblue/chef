"""Repeat the shared procedure's "## Always" section at SessionStart while a mission is ACTIVE.

After compaction a host keeps only the skill entry, so the rules a long mission needs
are gone exactly then. The section stays in one place: shared/skills/mission.md.
"""
import os

from chef.guards import mission as mission_guard
from chef.locations import PLUGIN_ROOT

PROCEDURE = os.path.join(PLUGIN_ROOT, "shared", "skills", "mission.md")
HEADING = "## Always"


def rules():
    with open(PROCEDURE, encoding="utf-8") as handle:
        _, _, rest = handle.read().partition(HEADING + "\n")
    return rest.split("\n## ", 1)[0].strip()


def reminder(payload, runtime):
    """SessionStart context for an ACTIVE mission, or "" when there is none."""
    located = mission_guard.locate_adapter(payload)
    if not located:
        return ""
    try:
        adapter = mission_guard.load_adapter(located.adapter_path, runtime=runtime, project=located.project)
        active = mission_guard.read_active(mission_guard.state_dir_of(located.project, adapter))
    except mission_guard.GuardOff:
        return ""
    if not active.id or active.corrupt:
        return ""
    session = str(payload.get("session_id") or "")
    owner = "This session owns it." if active.session and active.session == session else \
        "Another session holds it; take it over only through `mission enter --mode resume`."
    restored = " Context was restored: run `mission context` first. If this session still owns it, skip enter/resume." if payload.get("source") in ("compact", "resume") else ""
    return f"Chef mission `{active.id}` is ACTIVE here. {owner}{restored}\n\n{rules()}"
