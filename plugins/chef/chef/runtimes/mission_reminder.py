"""Mission rules that must survive compaction, and the SessionStart reminder that restores them.

A host keeps only the skill entry after compaction, so the shared procedure is gone
from context exactly when a long mission needs it. SessionStart re-adds these lines
whenever the working root has an ACTIVE mission. Each runtime SKILL.md carries the
same list under ``RULES_HEADING`` (a contract test keeps them identical).
"""
from chef.guards import mission as mission_guard

RULES_HEADING = "## Always"
RULES = (
    "Open or resume with `mission enter` before any project write. When the user asks for a mission, enter it whatever the size; S opens with `--force-tier`.",
    "The coordinator writes records, dispatches, and reports. It does not edit project files. Design (A) and plan (B) content comes from an author role; the coordinator publishes it.",
    "An author does not judge its own work. A revision that applies user answers or changes a contract returns to the author and gets a deep review before it is published.",
    "A, B, and C are the user's approvals. Do not skip, infer, or self-approve them. Only the user waives a gate, for one mission, recorded with `decision add`.",
    "Record questions, answers, and approvals with the question CLI. A chat-only question or approval is not a record.",
    "Three review rounds or a passed timebox means stop, diagnose, and ask. It never permits publishing without review.",
    "After compaction or resume, run `mission context` and re-read the shared procedure before the next action.",
)
# Only Claude's Agent tool inherits the parent model when ``model`` is omitted; the
# guard enforces this line there. Grok's skill states its own spawn rule.
RUNTIME_RULES = {
    "claude": ("A native role spawn passes the configured model. When the host cannot set the configured values, dispatch the role.",),
}
RESTORE_SOURCES = ("compact", "resume")


def rules_for(runtime):
    return RULES + RUNTIME_RULES.get(runtime, ())


def rules_markdown(runtime="claude"):
    return "\n".join(f"- {rule}" for rule in rules_for(runtime))


def active_mission(payload, runtime):
    """(mission id, owning session) for the working root, or None. Never raises."""
    located = mission_guard.locate_adapter(payload)
    if not located:
        return None
    try:
        adapter = mission_guard.load_adapter(located.adapter_path, runtime=runtime, project=located.project)
        state_dir = mission_guard.state_dir_of(located.project, adapter)
    except mission_guard.GuardOff:
        return None
    active = mission_guard.read_active(state_dir)
    if not active.id or active.corrupt:
        return None
    return active.id, active.session


def reminder(payload, runtime):
    """SessionStart context for an ACTIVE mission, or "" when there is none."""
    found = active_mission(payload, runtime)
    if not found:
        return ""
    mission_id, owner = found
    session = str(payload.get("session_id") or "")
    source = str(payload.get("source") or "")
    if owner and session and owner == session:
        first = "This session owns it."
    else:
        first = "Another session id holds it; take it over only through `mission enter --mode resume`."
    if source in RESTORE_SOURCES:
        first += " Context was just restored, so run `mission context` before anything else."
    return (
        f"Chef mission `{mission_id}` is ACTIVE in this workspace. {first}\n"
        f"Mission rules (the shared mission procedure has the details):\n{rules_markdown(runtime)}"
    )
