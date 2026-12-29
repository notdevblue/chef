"""Role routing by priority, validated quality, service-health backoff, and rotation."""

import time

from chef.roles.tool_policy import covers

RUNTIMES = ("claude", "codex", "grok")
ROLES = ("researcher", "dev-small", "dev-medium", "verifier", "code-reviewer", "reviewer-small")
ALIASES = {"research": "researcher", "implement": "dev-medium", "implementSmall": "dev-small",
           "verify": "verifier", "review": "code-reviewer", "audit": "code-reviewer",
           "reviewSmall": "reviewer-small"}
MIN_QUALITY_SAMPLES = 5
RATE_LIMIT_COOLDOWN = 5 * 3600
QUOTA_MARKERS = (
    "you've hit your 5-hour limit", "you've hit your weekly limit", "you've hit your usage limit",
    "usage limit reached", "quota exceeded",
)


def known_preference(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip().casefold() not in (
        "inherit", "unknown", "default", "definition")


def role_name(value):
    if not isinstance(value, str):
        raise ValueError("worker role must be a string")
    value = value.removeprefix("chef:")
    value = ALIASES.get(value, value)
    if value not in ROLES:
        raise ValueError("unsupported Chef worker role: " + ", ".join(ROLES) + "; aliases: " + ", ".join(f"{key}={item}" for key, item in ALIASES.items()))
    return value


def candidate_key(value):
    return value.get("runtime"), value.get("profile")


def select(candidates, *, role, required_tools=(), quality=(), previous=None,
           independent=False, cursor=0, condition=""):
    """Priority tier, then runtime, then one account. Continuations stay on their account."""
    if not isinstance(candidates, (list, tuple)):
        raise ValueError("worker candidates must be an array")
    if not any(isinstance(row, dict) and row.get("profile") is not None for row in candidates):
        return _select_runtime(candidates, role=role, required_tools=required_tools,
                               quality=quality, previous=previous, independent=independent,
                               cursor=cursor, condition=condition)
    role = role_name(role)
    if (not isinstance(required_tools, (list, tuple, set))
            or any(not isinstance(tool, str) or not tool for tool in required_tools)
            or type(cursor) is not int or cursor < 0):
        raise ValueError("invalid worker selection arguments")
    eligible, seen = [], set()
    for row in candidates:
        if (not isinstance(row, dict) or row.get("runtime") not in RUNTIMES
                or not isinstance(row.get("profile"), str) or not row["profile"]
                or type(row.get("priority", 100)) is not int
                or not isinstance(row.get("roles", []), (list, tuple))
                or not isinstance(row.get("tools", []), (list, tuple))):
            raise ValueError("invalid account candidate")
        key = candidate_key(row)
        if key in seen:
            raise ValueError("duplicate eligible worker profile")
        seen.add(key)
        if (row.get("available") is True and role in {role_name(item) for item in row.get("roles", [])}
                and covers(row.get("tools", []), required_tools)):
            eligible.append(row)
    if not eligible:
        raise unavailable_error(candidates)
    if isinstance(previous, dict) and not independent:
        original = next((row for row in eligible if candidate_key(row) == candidate_key(previous)
                         and row.get("accountKey") == previous.get("accountKey")), None)
        if original is not None:
            return {"runtime": original["runtime"], "profile": original["profile"],
                    "priority": original.get("priority", 100),
                    "reason": "continue the eligible original account", "fresh": False}
    eligible = _narrow_role_tier(eligible)
    priority = min(row.get("priority", 100) for row in eligible)
    tier = [row for row in eligible if row.get("priority", 100) == priority]
    # Collapse observed account aliases and duplicate directory bindings.
    distinct = {}
    for row in tier:
        distinct.setdefault((row["runtime"], row.get("accountKey") or row["profile"]), row)
    tier = list(distinct.values())
    runtime_count = len({row["runtime"] for row in tier})
    representatives = []
    for runtime in RUNTIMES:
        pool = [row for row in tier if row["runtime"] == runtime]
        if not pool:
            continue
        tied = sorted(pool, key=lambda row: row["profile"])
        representatives.append(tied[(cursor // runtime_count) % len(tied)])
    runtime_order = [row["runtime"] for row in representatives]
    service_cursor = RUNTIMES.index(runtime_order[cursor % len(runtime_order)])
    routed = _select_runtime(representatives, role=role, required_tools=required_tools,
                             quality=quality, independent=True, cursor=service_cursor, condition=condition)
    chosen = next(row for row in representatives if row["runtime"] == routed["runtime"])
    return {**routed, "profile": chosen["profile"], "priority": priority,
            "reason": f"profile priority {priority}; " + routed["reason"]}


def _select_runtime(candidates, *, role, required_tools=(), quality=(), previous=None,
           independent=False, cursor=0, condition=""):
    """Quality decides only at five samples and a 0.2 success or 0.5 rework gap; otherwise rotate."""
    role = role_name(role)
    if not isinstance(candidates, (list, tuple)):
        raise ValueError("worker candidates must be an array")
    if not isinstance(required_tools, (list, tuple, set)) or any(
            not isinstance(tool, str) or not tool for tool in required_tools):
        raise ValueError("required tools must be nonempty names")
    if type(cursor) is not int or cursor < 0:
        raise ValueError("routing cursor must be a nonnegative integer")
    eligible = {}
    for candidate in candidates:
        if not isinstance(candidate, dict) or candidate.get("runtime") not in RUNTIMES:
            raise ValueError("invalid worker candidate")
        runtime = candidate["runtime"]
        if runtime in eligible:
            raise ValueError("duplicate eligible worker runtime")
        roles = candidate.get("roles", ())
        tools = candidate.get("tools", ())
        if not isinstance(roles, (list, tuple)) or not isinstance(tools, (list, tuple)):
            raise ValueError("candidate roles and tools must be arrays")
        if (candidate.get("available") is True and role in {role_name(item) for item in roles}
                and covers(tools, required_tools)):
            eligible[runtime] = candidate
    if not eligible:
        raise unavailable_error(candidates)
    if previous is not None and not independent:
        previous_runtime = previous.get("runtime") if isinstance(previous, dict) else previous
        if previous_runtime in eligible:
            return {"runtime": previous_runtime, "reason": "continue the eligible original worker", "fresh": False}
    best = min(_role_priority(row) for row in eligible.values())
    eligible = {runtime: row for runtime, row in eligible.items() if _role_priority(row) == best}
    if len(eligible) == 1:
        return {"runtime": next(iter(eligible)), "reason": "only candidate with required capabilities", "fresh": True}

    observations = {}
    for row in quality:
        if (not isinstance(row, dict) or row.get("runtime") not in eligible
                or row.get("role") != role or row.get("condition") != condition
                or row.get("policy", "") != eligible[row["runtime"]].get("policy", "")
                or any(not known_preference(eligible[row["runtime"]].get(name))
                       or row.get(name) != eligible[row["runtime"]][name] for name in ("model", "effort"))):
            continue
        samples, successes, rework = row.get("samples"), row.get("successes"), row.get("rework")
        if (type(samples) is int and samples >= MIN_QUALITY_SAMPLES and type(successes) is int
                and 0 <= successes <= samples and type(rework) is int and rework >= 0):
            observations[row["runtime"]] = (successes / samples, rework / samples)
    if len(observations) == len(eligible):
        best = max(observations, key=lambda name: (observations[name][0], -observations[name][1]))
        others = [value for name, value in observations.items() if name != best]
        success, rework = observations[best]
        if all(success - value[0] >= 0.2 - 1e-12 or (
                success >= value[0] and value[1] - rework >= 0.5) for value in others):
            return {"runtime": best, "reason": "matched validated outcomes show lower rework or higher success", "fresh": True}

    order = RUNTIMES[cursor % len(RUNTIMES):] + RUNTIMES[:cursor % len(RUNTIMES)]
    chosen = next(runtime for runtime in order if runtime in eligible)
    return {"runtime": chosen, "reason": "rotating equal candidates", "fresh": True}


def _role_priority(row):
    value = row.get("rolePriority", 100)
    return value if type(value) is int else 100


def _narrow_role_tier(rows):
    best = min(_role_priority(row) for row in rows)
    return [row for row in rows if _role_priority(row) == best]


def unavailable_error(candidates, message="no available worker satisfies the role and required tools"):
    """Keep the routing failure text and attach each unavailable candidate's reason."""
    error = ValueError(message)
    rows = [_unavailable_row(row) for row in candidates
            if isinstance(row, dict) and row.get("available") is not True]
    if rows:
        error.code = "worker_unavailable"
        error.unavailable = rows
    return error


def limit_kind(code="", message=""):
    """Quota codes and usage-limit phrases cool down longer; every other limit stays transient."""
    text = str(message or "").lower()
    if code == "usage_limit_reached" or any(marker in text for marker in QUOTA_MARKERS):
        return "quota"
    return "transient"


def rate_limit_until(evidence, failures=1):
    """Honor a parsed retry delay; quota waits five hours, transient uses the short ladder."""
    now = time.time()
    evidence = evidence if isinstance(evidence, dict) else {}
    retry = evidence.get("retryAfter")
    if type(retry) in (int, float) and retry >= 0:
        return now + retry
    kind = evidence.get("kind")
    if kind not in ("quota", "transient"):
        kind = limit_kind("", evidence.get("error"))
    if kind == "quota":
        return now + RATE_LIMIT_COOLDOWN
    step = failures if type(failures) is int and failures >= 1 else 1
    return now + min(60 * 2 ** (step - 1), 900)


def unavailable_failure(candidates):
    rows = [row for row in candidates if isinstance(row, dict)]
    if not rows or any(row.get("available") is True for row in rows):
        return None
    usable = [row for row in rows if row.get("unavailableReason") == "observed account rate-limit backoff"]
    if not usable:
        return None
    retries = [row["retryAfter"] for row in usable if type(row.get("retryAfter")) in (int, float)]
    failure = {"errorCode": "rate_limited"}
    if retries:
        failure["retryAfter"] = min(retries)
    blocked = [row for row in rows if row not in usable]
    if blocked:
        failure["unavailable"] = [_unavailable_row(row) for row in blocked]
    return failure


def _unavailable_row(row):
    item = {"runtime": row.get("runtime")}
    if isinstance(row.get("profile"), str) and row["profile"]:
        item["profile"] = row["profile"]
    reason = row.get("error") or row.get("unavailableReason") or "unavailable"
    item["reason"] = str(reason)[:300]
    return item


def overlaps(project, first, second):
    from pathlib import Path
    from chef.infrastructure import paths

    def identity(name):
        path = Path(project, name)
        try:
            value = path.stat()
            return ("file", value.st_dev, value.st_ino)
        except (FileNotFoundError, NotADirectoryError):
            return ("path", paths.canonical_path(path))
    if {identity(name) for name in first} & {identity(name) for name in second}:
        return True
    first_paths = [paths.canonical_path(Path(project, name)) for name in first]
    second_paths = [paths.canonical_path(Path(project, name)) for name in second]
    return any(left == right or paths.inside_root(left, right) or paths.inside_root(right, left)
               for left in first_paths for right in second_paths)


def check_conflicts(store, request):
    from chef.health.service import live_lease
    from chef.infrastructure import paths
    from chef.workers.controller import ACTIVE_STATUSES, READ_ONLY
    from chef.workers.store import request_identity

    key, _ = request_identity(request)
    writes = request["files"] if request["role"].removeprefix("chef:") not in READ_ONLY else []
    reads = request["inputPaths"]
    owners = {}
    for record in store.list(metadata=True):
        other = record.get("request", {})
        if (record.get("status") not in ACTIVE_STATUSES or record["key"] == key
                or not paths.same_path(other.get("project"), request["project"])
                or not live_lease(request["project"], other, owners)):
            continue
        other_writes = other.get("files", []) if other.get("role", "").removeprefix("chef:") not in READ_ONLY else []
        if overlaps(request["project"], writes, other_writes + other.get("inputPaths", [])) or overlaps(
                request["project"], reads, other_writes):
            raise ValueError("worker file scope conflicts with an existing job; inspect or finish it first")
