"""One role tool policy for every Chef runtime.

Capabilities are read, execute, and write. The name tables beside them are the
only runtime spellings. Query roles (researcher, code-reviewer, reviewer-small)
have a query shell, and the sandbox stays read-only where the runtime has one.
verifier is execute without write. Its sandbox is workspace so builds and tests
can record output, including when the supervisor runs the registered plan.
dev-small and dev-medium keep a shell; managed Grok omits write tools and the
supervisor applies proposals. Native Grok includes write tools because that
spawn has no proposal applier.

Codex agent TOML has no tool allowlist. The sandbox flag is chosen here.
"""

from chef.workers.role_settings import ROLES

CAPABILITIES = {
    "researcher": frozenset({"read", "execute"}),
    "code-reviewer": frozenset({"read", "execute"}),
    "reviewer-small": frozenset({"read", "execute"}),
    "verifier": frozenset({"read", "execute"}),
    "dev-small": frozenset({"read", "execute", "write"}),
    "dev-medium": frozenset({"read", "execute", "write"}),
}
QUERY_ROLES = frozenset({"researcher", "code-reviewer", "reviewer-small"})
NAMES = {
    "claude": {
        "read": ("Read", "Grep", "Glob"),
        "execute": ("Bash", "PowerShell"),
        "write": ("Write", "Edit"),
    },
    "grok": {
        "read": ("read_file", "grep", "list_dir"),
        "execute": ("run_terminal_cmd",),
        "write": ("search_replace", "write"),
    },
}
# Host tools that are not a capability. Agent is the Claude dev-medium native
# delegate; managed workers still refuse delegation. Web stays on researcher.
EXTRAS = {
    ("claude", "researcher"): ("WebFetch", "WebSearch"),
    ("claude", "dev-medium"): ("Agent",),
    ("grok", "researcher"): ("web_search", "web_fetch"),
}
# Claude names the worker hook already accepts for a write role. They are not a
# second allowlist and are not passed to a CLI.
STRUCTURED_EDITS = ("MultiEdit", "NotebookEdit")
PATCH_NAMES = ("apply_patch", "ApplyPatch")
WRITE_FAMILY = (*STRUCTURED_EDITS, *PATCH_NAMES)
ALIASES = {
    "read_file": "Read",
    "list_dir": "Glob",
    "glob": "Glob",
    "grep": "Grep",
    "web_search": "WebSearch",
    "web_fetch": "WebFetch",
    "run_terminal_command": "Bash",
    "run_terminal_cmd": "Bash",
    "Shell": "Bash",
    "search_replace": "Edit",
    "hashline_edit": "Edit",
    "StrReplace": "Edit",
    "write": "Write",
    "EditNotebook": "NotebookEdit",
}
SHELL_NAMES = NAMES["claude"]["execute"]
_CLI_DROP = {"PowerShell", "Agent"}
_GROK_BLOCKED = (
    *NAMES["grok"]["execute"], *NAMES["grok"]["write"],
    "Bash", "PowerShell", "run_terminal_command", "Shell",
    "Write", "Edit", *WRITE_FAMILY, "hashline_edit", "StrReplace",
)


def _role(role):
    if role not in CAPABILITIES:
        raise ValueError("unsupported Chef worker role")
    return role


def canonical(name):
    return ALIASES.get(name, name)


def covers(available, required):
    """Required tools match when every name canonicalizes into the advertisement."""
    have = {canonical(item) for item in available}
    return {canonical(item) for item in required}.issubset(have)


def can(role, capability):
    return capability in CAPABILITIES[_role(role)]


def query_only(role):
    return _role(role) in QUERY_ROLES


def command_shell(role):
    """Unrestricted shell. Query roles run a Chef read query, not a general shell read."""
    return can(role, "execute") and not query_only(role)


def tools(runtime, role, *, native=False):
    """Project the allowlist. native is the role file; otherwise the managed CLI."""
    if runtime not in ("claude", "grok", "codex"):
        raise ValueError("unsupported worker runtime")
    role = _role(role)
    kind = "grok" if runtime == "grok" else "claude"
    names = []
    for capability in ("read", "execute", "write"):
        if capability not in CAPABILITIES[role]:
            continue
        if runtime == "grok" and capability == "write" and not native:
            continue
        names.extend(NAMES[kind][capability])
    names.extend(EXTRAS.get((kind, role), ()))
    if not native and kind == "claude":
        names = [name for name in names if name not in _CLI_DROP]
    return tuple(names)


def advertised(runtime, role):
    """Names routing can require. Grok write roles advertise the supervisor proposal."""
    if runtime not in ("claude", "grok", "codex"):
        raise ValueError("unsupported worker runtime")
    role = _role(role)
    if runtime == "grok":
        names = list(tools("grok", role, native=False))
        if can(role, "write"):
            names.extend(("Write", "Edit", "Delete"))
        return tuple(names)
    if runtime == "codex":
        return tuple(name for name in tools("codex", role, native=True) if name != "Agent")
    return tools("claude", role, native=False)


def hook_names(role, *, shell):
    """Claude names the worker hook allows after runtime aliases are normalized."""
    role = _role(role)
    names = set(NAMES["claude"]["read"])
    names.update(name for name in EXTRAS.get(("claude", role), ()) if name != "Agent")
    if shell and can(role, "execute"):
        names.update(SHELL_NAMES)
    if can(role, "write"):
        names.update(NAMES["claude"]["write"])
        names.update(WRITE_FAMILY)
    return names


def grok_sandbox(role):
    return "read-only" if query_only(role) else "workspace"


def codex_sandbox(role, *, inherit_dev=True):
    """None means the managed dev worker inherits the selected Codex policy."""
    role = _role(role)
    if role in QUERY_ROLES:
        return "read-only"
    if inherit_dev and can(role, "write"):
        return None
    return "workspace-write"


def grok_denied(role):
    """Managed Grok blocks every name the CLI allowlist does not grant, plus delegation."""
    allowed = {canonical(name) for name in tools("grok", _role(role), native=False)}
    denied = [name for name in _GROK_BLOCKED if canonical(name) not in allowed]
    denied.append("spawn_subagent")
    return denied


def known_roles():
    if set(CAPABILITIES) != set(ROLES):
        raise ValueError("role tool policy does not match the shipped roles")
    return ROLES


def read_capabilities(tools, query_names=(), *, structured=True):
    """Map a host tool list onto the read queries that list can perform."""
    tools = {canonical(tool) for tool in tools}
    result = []
    if structured and tools.intersection(SHELL_NAMES):
        result.extend(("read.file", "read.exists", "read.search"))
        result.extend("query:" + name for name in sorted(query_names))
    else:
        if "Read" in tools:
            result.append("read.file")
        if "Glob" in tools:
            result.append("read.exists")
        if "Grep" in tools:
            result.append("read.search")
    return result
