"""Durable, token-fenced worker jobs shared by local Chef sessions.

    Store.reserve(request, candidates) returns {created, key, token, route, ...}.
    start records the supervisor PID; finish publishes the result. Repeating a
    request returns the existing job even if it failed or its owner disappeared.
    Explicit new attempts require a changed request (for example attempt=2), so
    uncertain partial edits are never retried merely because a process died.

Requests require project, mission, unit, role, inputDigest, ownerRuntime and
ownerSession. Additional JSON fields such as prompt, condition, requiredTools,
attempt, previous and independent participate in the idempotency identity.
Quality can only be added explicitly by a coordinator after independent checks.
The registry contains compact metadata and hashes of immutable request/result
payloads. Payloads are published durably before their references, and legacy
inline records are hydrated and migrated on the next mutation.
"""

import contextlib
import copy
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from chef.infrastructure.locking import FileLock
from chef.infrastructure.storage import atomic_write_bytes, atomic_write_json, make_private_directory
from chef.verification.execution import process_owner_alive, process_start
from chef.workers import admission, routing

STATUSES = {"reserved", "running", "completed", "failed", "needs-inspection", "cancelled"}
TERMINAL = {"completed", "failed", "cancelled"}
ACTIVE = routing.ACTIVE
MAX_STATE_BYTES = 32 * 1024 * 1024
MAX_REQUEST_BYTES = 1024 * 1024
MAX_RESULT_BYTES = 4 * 1024 * 1024
REQUEST_SUMMARY = ("project", "mission", "unit", "role", "inputDigest", "ownerRuntime", "ownerSession",
                   "files", "inputPaths", "condition")


def reservation_released(record):
    return record.get("status") == "failed" and (record.get("result") or {}).get("errorCode") == "reservation_released"


def machine_directory():
    return Path(os.environ.get("CHEF_WORKERS_HOME") or Path.home() / ".chef/workers").absolute()


def open_store(request=None, store=None, home=None):
    """Job records live in the mission store. Explicit store/home stay self-contained."""
    if store is not None:
        return store
    if home:
        return Store(home)
    if request is not None:
        from chef.workers.controller import ownership

        _, owner = ownership(request)
        return Store(Path(owner["state"]) / owner["mission"] / "workers", machine=Store(machine_directory()))
    return Store()


def bump_load(state, route, delta):
    if not delta or not isinstance(route, dict):
        return
    load = state.setdefault("load", {"runtime": {}, "account": {}})
    if not isinstance(load.get("runtime"), dict) or not isinstance(load.get("account"), dict):
        state["load"] = load = {"runtime": {}, "account": {}}
    runtime = route.get("runtime")
    if runtime in routing.RUNTIMES:
        count = load["runtime"].get(runtime, 0) + delta
        if count > 0:
            load["runtime"][runtime] = count
        else:
            load["runtime"].pop(runtime, None)
    if route.get("accountKey"):
        key = "account:" + route["accountKey"]
    elif route.get("profile"):
        key = "profile:" + route["profile"]
    else:
        return
    count = load["account"].get(key, 0) + delta
    if count > 0:
        load["account"][key] = count
    else:
        load["account"].pop(key, None)


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def request_identity(request):
    if not isinstance(request, dict):
        raise ValueError("worker request must be an object")
    value = copy.deepcopy(request)
    for name in ("project", "mission", "unit", "inputDigest", "ownerSession"):
        if not isinstance(value.get(name), str) or not value[name].strip() or any(
                char in value[name] for char in "\x00\r\n"):
            raise ValueError(f"worker request requires {name}")
    if value.get("ownerRuntime") not in routing.RUNTIMES:
        raise ValueError("unsupported owner runtime")
    root = Path(value["project"])
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("worker project must be an existing absolute directory")
    value["project"] = str(root.resolve())
    value["role"] = routing.role_name(value.get("role"))
    identity = root.stat()
    # Existing filesystem identity keeps aliases of a workspace in one job.
    stable = {name: item for name, item in value.items() if name not in ("ownerRuntime", "ownerSession", "ownerPid")}
    encoded = canonical({**stable, "project": [identity.st_dev, identity.st_ino]})
    if len(encoded.encode("utf-8")) > MAX_REQUEST_BYTES:
        raise ValueError("worker request exceeds size limit")
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), value


from chef.workers.records import JobRecords


class Store(JobRecords):
    def __init__(self, root=None, *, machine=None, create=True):
        default = machine_directory()
        self.root = Path(root or default).absolute()
        if create:
            make_private_directory(self.root)
        self.path = self.root / "registry.json"
        linked = os.environ.get("CHEF_MISSION_STORE")
        if machine is not None:
            self.machine = machine
        elif linked and self.root != default:
            self.machine = Store(default, create=create)
        else:
            self.machine = self
            if self.root == default:
                self._migrate_legacy()

    def _is_global(self):
        return self.machine is self and self.root == machine_directory()

    def _migrate_legacy(self):
        """One-time: drop terminal jobs from a file that has no routing load yet.

        In-flight jobs stay so a supervisor started against this file can finish.
        Later terminal jobs are not swept. Quality totals stay; the per-job list does not.
        """
        if not self.path.is_file():
            return
        with FileLock(self.root / "registry.lock", "Chef worker registry", timeout=10):
            try:
                raw = json.loads(self.path.read_bytes())
            except (OSError, ValueError):
                return
            if not isinstance(raw, dict) or ("load" in raw and not raw.get("qualityJobs")):
                return
            try:
                state = self._read()
            except (OSError, ValueError):
                return
            jobs = state.get("jobs")
            if not isinstance(jobs, dict):
                return
            for key in [key for key, job in jobs.items() if isinstance(job, dict) and job.get("status") in TERMINAL]:
                del jobs[key]
            state["load"] = {"runtime": {}, "account": {}}
            state["qualityJobs"] = []
            self._write(state)

    def _lock(self):
        return FileLock(self.root / "registry.lock", "Chef worker registry", timeout=10)

    def _read(self, *, required=False):
        if self.path.is_symlink():
            raise ValueError("worker registry cannot be a symbolic link")
        if not self.path.exists():
            if required:
                raise ValueError("bound worker registry is missing; inspect its interrupted or removed state: " + str(self.path))
            return {"schema": 1, "cursor": 0, "jobs": {}, "quality": [], "qualityJobs": [],
                    "serviceHealth": {}, "load": {"runtime": {}, "account": {}}}
        with self.path.open("rb") as stream:
            raw = stream.read(MAX_STATE_BYTES + 1)
        if len(raw) > MAX_STATE_BYTES:
            raise ValueError("worker registry exceeds size limit")
        value = json.loads(raw)
        if (not isinstance(value, dict) or value.get("schema") != 1 or type(value.get("cursor")) is not int
                or value["cursor"] < 0 or not isinstance(value.get("jobs"), dict)
                or not isinstance(value.get("quality"), list)
                or ("qualityJobs" in value and not isinstance(value.get("qualityJobs"), list))):
            raise ValueError("invalid worker registry")
        value.setdefault("qualityJobs", [])
        load = value.setdefault("load", {"runtime": {}, "account": {}})
        if (not isinstance(load, dict) or not isinstance(load.setdefault("runtime", {}), dict)
                or not isinstance(load.setdefault("account", {}), dict)):
            raise ValueError("invalid worker load")
        health = value.setdefault("serviceHealth", {})
        if not isinstance(health, dict):
            raise ValueError("invalid worker service health")
        for runtime, row in health.items():
            if (not isinstance(runtime, str) or not re.fullmatch(r"(?:claude|codex|grok)(?::[0-9a-f]{64})?", runtime)
                    or not isinstance(row, dict)
                    or row.get("reason") != "rate_limited" or type(row.get("retryAfter")) not in (int, float)
                    or type(row.get("failures")) is not int or row["failures"] < 1):
                raise ValueError("invalid worker service health record")
        for key, job in value["jobs"].items():
            if (not isinstance(job, dict) or job.get("key") != key or job.get("status") not in STATUSES
                    or not isinstance(job.get("token"), str) or not isinstance(job.get("request"), dict)
                    or (job.get("route") or {}).get("runtime") not in routing.RUNTIMES):
                raise ValueError("invalid worker job record")
            if "requestRef" in job:
                self._payload_path(job["requestRef"])
                if job.get("requestMetadataVersion") != 2:
                    # Older indices omitted conflict scope. Load only their
                    # requests for migration, never their historical results.
                    request = self._load_request(job)
                    job["request"] = {name: request.get(name) for name in REQUEST_SUMMARY}
                    job["requestMetadataVersion"] = 2
            if "resultRef" in job:
                self._payload_path(job["resultRef"])
        return value

    def _load_request(self, job):
        request = self._read_payload(job["requestRef"], MAX_REQUEST_BYTES)
        if not isinstance(request, dict) or any(request.get(name) != expected
                for name, expected in job["request"].items() if name in REQUEST_SUMMARY):
            raise ValueError("worker request payload differs from its index")
        return request

    def _hydrate(self, job):
        if "requestRef" in job:
            job["request"] = self._load_request(job)
            job.pop("requestRef")
        if "resultRef" in job:
            job["result"] = self._read_payload(job.pop("resultRef"), MAX_RESULT_BYTES)
            if not isinstance(job["result"], dict):
                raise ValueError("worker result payload must be an object")
        return job

    def _write(self, value):
        # Payloads are immutable and durable before the index publishes their
        # references. A crash may leave an unreferenced payload, never a record
        # pointing to an incomplete write.
        index = copy.deepcopy(value)
        for job in index["jobs"].values():
            if "requestRef" not in job:
                request = job["request"]
                job["requestRef"] = self._write_payload(request, MAX_REQUEST_BYTES)
                job["request"] = {name: request.get(name) for name in REQUEST_SUMMARY}
                job["requestMetadataVersion"] = 2
            if "result" in job:
                job["resultRef"] = self._write_payload(job.pop("result"), MAX_RESULT_BYTES)
        if self._is_global():
            index["qualityJobs"] = []
        if len((json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8")) > MAX_STATE_BYTES:
            raise ValueError("worker registry exceeds size limit")
        atomic_write_json(self.path, index, durable=True)

    def _payload_path(self, reference):
        if not isinstance(reference, str) or not re.fullmatch(r"[0-9a-f]{64}", reference):
            raise ValueError("invalid worker payload reference")
        directory = self.root / "payloads"
        if directory.is_symlink():
            raise ValueError("worker payload directory cannot be a symbolic link")
        return directory / (reference + ".json")

    def _read_payload(self, reference, limit):
        path = self._payload_path(reference)
        if path.is_symlink():
            raise ValueError("worker payload cannot be a symbolic link")
        try:
            with path.open("rb") as stream:
                raw = stream.read(limit + 1)
        except OSError as error:
            raise ValueError("worker payload is unavailable") from error
        if len(raw) > limit or hashlib.sha256(raw).hexdigest() != reference:
            raise ValueError("worker payload hash or size differs")
        return json.loads(raw)

    def _write_payload(self, value, limit):
        raw = canonical(value).encode("utf-8")
        if len(raw) > limit:
            raise ValueError("worker payload exceeds size limit")
        reference = hashlib.sha256(raw).hexdigest()
        path = self._payload_path(reference)
        make_private_directory(path.parent)
        if path.exists() or path.is_symlink():
            self._read_payload(reference, limit)
        else:
            atomic_write_bytes(path, raw, durable=True)
        return reference

    def _reconcile(self, state):
        changed, left = False, []
        for job in state["jobs"].values():
            # Reservation callers are short-lived CLI commands, not worker
            # owners. Only a claimed running supervisor has a process lifetime.
            if job["status"] == "running" and not process_owner_alive(job):
                left.append(job.get("route"))
                job.update(status="needs-inspection", updatedAt=now(),
                           recoveryReason="worker owner exited; inspect partial changes before any new attempt")
                changed = True
        return changed, left

    @contextlib.contextmanager
    def _routing(self, state):
        """Machine routing document. The same object when this store is the shared file."""
        if self.machine is self:
            state.setdefault("load", {"runtime": {}, "account": {}})
            yield state
            return
        with self.machine._lock():
            machine = self.machine._read()
            yield machine
            self.machine._write(machine)

    def reserve(self, request, candidates, *, previous=None, independent=False, admission_context=None):
        key, request = request_identity(request)
        with admission.lease(request["project"], self.root, supplied=admission_context) as admitted, self._lock():
            required_index = admitted.registry_required(self.root)
            state = self._read(required=required_index)
            changed, left = self._reconcile(state)
            with self._routing(state) as routing_state:
                return self._reserve_locked(admitted, state, routing_state, key, request, candidates, previous,
                                            independent, required_index, changed, left)

    def _reserve_locked(self, admitted, state, routing_state, key, request, candidates, previous, independent,
                        required_index, changed, left):
        for route in left:
            bump_load(routing_state, route, -1)
        if key in state["jobs"]:
            existing = state["jobs"][key]["request"]
            if any(existing[name] != request[name] for name in ("ownerRuntime", "ownerSession")):
                raise ValueError("worker ownership differs; explicitly recover after validating mission ownership")
            if changed:
                self._write(state)
            return {**self._hydrate(copy.deepcopy(state["jobs"][key])), "created": False}
        available = self._healthy_candidates(routing_state, candidates)
        try:
            route = routing.select(available, role=request["role"],
                required_tools=request.get("requiredTools", ()), load=routing_state["load"],
                quality=routing_state["quality"], previous=previous or request.get("previous"),
                independent=independent or request.get("independent", False), cursor=routing_state["cursor"],
                condition=request.get("condition", ""))
        except ValueError as unavailable:
            failure = routing.unavailable_failure(available)
            if failure is not None:
                from chef.workers.role_settings import RoutingError
                raise RoutingError(failure["errorCode"], failure.get("retryAfter"), failure.get("unavailable")) from unavailable
            raise
        selected = next(item for item in available if routing.candidate_key(item) == routing.candidate_key(route)
                        and item.get("available") is True)
        route["policy"] = selected.get("policy", "")
        route["model"] = selected.get("model")
        route["effort"] = selected.get("effort")
        route["rolePriority"] = selected.get("rolePriority", 100)
        if "sources" in selected:
            route["sources"] = selected["sources"]
        route["profile"] = selected.get("profile")
        for field in ("binding", "accountKey", "native"):
            if field in selected:
                route[field] = copy.deepcopy(selected[field])
        if route.get("profile"):
            unavailable = [{"profile": item["profile"],
                            "reason": item.get("error") or item.get("unavailableReason") or "required capabilities unavailable"}
                           for item in available if item.get("profile")
                           and item.get("priority", 100) < selected.get("priority", 100)]
            if unavailable:
                route["higherPriorityUnavailable"] = unavailable
        # Bootstrap only a never-published index before requiring it. This
        # leaves every ordinary first-admission crash safely retryable.
        # The project lease rejects deletion of an already-required index.
        if not self.path.exists():
            if required_index:
                raise ValueError("bound worker registry disappeared during admission")
            self._write(state)
        admitted.require_registry(self.root)
        job = {"key": key, "token": secrets.token_hex(16), "request": request, "route": route,
               "status": "reserved", "pid": os.getpid(), "processStart": process_start(os.getpid()),
               "createdAt": now(), "updatedAt": now(), "cancelRequested": False}
        state["jobs"][key] = job
        bump_load(routing_state, route, 1)
        routing_state["cursor"] = routing_state["cursor"] + 1 if route.get("profile") else (routing.RUNTIMES.index(route["runtime"]) + 1) % len(routing.RUNTIMES)
        self._write(state)
        return {**copy.deepcopy(job), "created": True}

    def _healthy_candidates(self, state, candidates, *, exclude=()):
        clock = time.time()
        result = []
        for candidate in candidates:
            runtime = candidate.get("runtime")
            health = state["serviceHealth"].get(self._health_key(runtime, candidate.get("accountKey") or candidate.get("profile")), {})
            selectable = candidate.get("available") is True
            backed_off = selectable and health.get("retryAfter", 0) > clock
            available = (selectable and runtime not in exclude
                         and routing.candidate_key(candidate) not in exclude and not backed_off)
            overlaid = {**candidate, "available": available}
            if backed_off:
                overlaid.update(unavailableReason="observed account rate-limit backoff",
                                retryAfter=health["retryAfter"])
            result.append(overlaid)
        return result

    def _health_key(self, runtime, profile=None):
        if runtime not in routing.RUNTIMES:
            raise ValueError("unsupported worker runtime")
        if profile is None:
            return runtime
        if not isinstance(profile, str) or not profile.strip():
            raise ValueError("worker profile must be a nonempty opaque identifier")
        return runtime + ":" + hashlib.sha256(profile.encode("utf-8")).hexdigest()

    def health(self):
        if self.machine is not self:
            return self.machine.health()
        with self._lock():
            return copy.deepcopy(self._read()["serviceHealth"])

    def note_rate_limit(self, runtime, evidence, *, profile=None):
        """Back off local new attempts after an actual model rate-limit error.

        retryAfter is our bounded retry delay, not an estimate of the account's
        remaining quota or the provider's reset time. Authentication success
        deliberately does not clear it.
        """
        if self.machine is not self:
            return self.machine.note_rate_limit(runtime, evidence, profile=profile)
        if runtime not in routing.RUNTIMES or not isinstance(evidence, dict) or not evidence:
            raise ValueError("rate limit requires a runtime and observed error evidence")
        canonical(evidence)
        key = self._health_key(runtime, profile)
        with self._lock():
            state = self._read()
            previous = state["serviceHealth"].get(key, {})
            failures = min(previous.get("failures", 0) + 1, 5)
            delay = min(60 * 2 ** (failures - 1), 900)
            row = {"reason": "rate_limited", "retryAfter": time.time() + delay,
                   "observedAt": now(), "failures": failures, "evidence": copy.deepcopy(evidence)}
            state["serviceHealth"][key] = row
            self._write(state)
            return copy.deepcopy(row)

    def note_model_success(self, runtime, *, profile=None):
        """Clear backoff only after an actual successful model invocation."""
        if self.machine is not self:
            return self.machine.note_model_success(runtime, profile=profile)
        key = self._health_key(runtime, profile)
        with self._lock():
            state = self._read()
            if state["serviceHealth"].pop(key, None) is not None:
                self._write(state)

    def reroute(self, key, token, candidates, evidence, *, exclude=()):
        """Move a proven pre-work failure to an untried runtime, at most once each.

        A same-host selection returns to reserved so the native host can take
        the handoff after its supervisor exits. The logical job/token remain.
        """
        if not isinstance(evidence, dict) or evidence.get("beforeWork") is not True:
            raise ValueError("rerouting requires observed beforeWork evidence")
        canonical(evidence)
        with self._lock():
            state = self._read()
            job = self._owned(state, key, token)
            if job["status"] != "running" or job["cancelRequested"]:
                raise ValueError("only the active noncancelled worker may reroute")
            history = job.get("attemptHistory", [])
            tried = {routing.candidate_key(attempt["route"]) for attempt in history} | {routing.candidate_key(job["route"])} | set(exclude)
            tried_accounts = {route["accountKey"] for route in [job["route"], *(item["route"] for item in history)]
                              if route.get("accountKey")}
            old_route = copy.deepcopy(job["route"])
            job["attemptHistory"] = [*history, {"route": job["route"], "evidence": copy.deepcopy(evidence), "endedAt": now()}]
            job["updatedAt"] = now()
            request = job["request"]
            with self._routing(state) as routing_state:
                available = self._healthy_candidates(routing_state, candidates, exclude=tried)
                available = [{**item, "available": item.get("available") is True and item.get("accountKey") not in tried_accounts}
                             for item in available]
                try:
                    route = routing.select(available, role=request["role"],
                        required_tools=request.get("requiredTools", ()), load=routing_state["load"],
                        quality=routing_state["quality"], independent=True, cursor=routing_state["cursor"],
                        condition=request.get("condition", ""))
                except ValueError as unavailable:
                    self._write(state)
                    failure = routing.unavailable_failure(available)
                    if failure is not None:
                        from chef.workers.role_settings import RoutingError
                        raise RoutingError(failure["errorCode"], failure.get("retryAfter"), failure.get("unavailable")) from unavailable
                    raise
                selected = next(item for item in available if routing.candidate_key(item) == routing.candidate_key(route))
                route.update({field: selected.get(field) for field in ("policy", "model", "effort", "profile")})
                route["rolePriority"] = selected.get("rolePriority", 100)
                if "sources" in selected:
                    route["sources"] = copy.deepcopy(selected["sources"])
                for field in ("binding", "accountKey", "native"):
                    if field in selected:
                        route[field] = copy.deepcopy(selected[field])
                job.update(route=route, updatedAt=now())
                if route.get("native", route["runtime"] == request["ownerRuntime"] and not request.get("managedExecution")):
                    job["status"] = "reserved"
                bump_load(routing_state, old_route, -1)
                bump_load(routing_state, route, 1)
                routing_state["cursor"] = routing_state["cursor"] + 1 if route.get("profile") else (routing.RUNTIMES.index(route["runtime"]) + 1) % len(routing.RUNTIMES)
                self._write(state)
                return copy.deepcopy(job)

    def _owned(self, state, key, token, *, hydrate=True):
        job = state["jobs"].get(key)
        if not job or not secrets.compare_digest(job["token"], token):
            raise ValueError("worker job ownership differs")
        return self._hydrate(job) if hydrate else job
