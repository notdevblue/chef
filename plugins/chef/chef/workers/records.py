"""Job mutations for one mission worker registry."""

import copy
import os
import secrets
from chef.verification.execution import process_start
from chef.workers import admission, routing
from chef.workers.store import (
    ACTIVE, MAX_RESULT_BYTES, TERMINAL, bump_load, canonical, now, reservation_released,
)


class JobRecords:

    def start(self, key, token, pid):
        if type(pid) is not int or not 0 < pid <= 0x7FFFFFFF:
            raise ValueError("worker PID must be a positive integer")
        with self._lock():
            state = self._read()
            job = self._owned(state, key, token, hydrate=False)
            if job["status"] != "reserved" or job["cancelRequested"]:
                raise ValueError("worker job is not available for launch")
            job.update(status="running", pid=pid, processStart=process_start(pid), updatedAt=now())
            self._write(state)
            result = copy.deepcopy(job)
        return self._hydrate(result)

    def finish(self, key, token, result, status=None):
        if not isinstance(result, dict):
            raise ValueError("worker result must be an object")
        status = status or ("completed" if result.get("ok") is True else "failed")
        if status not in TERMINAL | {"needs-inspection"}:
            raise ValueError("invalid terminal worker status")
        canonical(result)
        with self._lock():
            state = self._read()
            job = self._owned(state, key, token, hydrate=False)
            if job["status"] in TERMINAL:
                self._hydrate(job)
                if job.get("result") == result and job["status"] == status:
                    return copy.deepcopy(job)
                raise ValueError("worker result is already final")
            previous, route = job["status"], job.get("route")
            job.pop("resultRef", None)
            job.update(status=status, result=copy.deepcopy(result), updatedAt=now())
            self._drop_active(state, previous, route, status)
            output = copy.deepcopy(job)
        return self._hydrate(output)

    def _drop_active(self, state, previous, route, status):
        with self._routing(state) as routing_state:
            if previous in ACTIVE and status not in ACTIVE:
                bump_load(routing_state, route, -1)
            self._write(state)

    def get(self, key, *, reconcile=True):
        with self._lock():
            state = self._read()
            if reconcile:
                self._write_reconcile(state)
            job = state["jobs"].get(key)
            if job is None:
                raise ValueError("worker job was not found")
            result = copy.deepcopy(job)
        return self._hydrate(result)

    def list(self, *, metadata=False):
        with self._lock():
            state = self._read()
            self._write_reconcile(state)
            jobs = copy.deepcopy(list(state["jobs"].values()))
        return jobs if metadata else [self._hydrate(job) for job in jobs]

    def _write_reconcile(self, state):
        changed, left = self._reconcile(state)
        if not changed:
            return
        with self._routing(state) as routing_state:
            for route in left:
                bump_load(routing_state, route, -1)
            self._write(state)

    def scoped_jobs(self, project):
        """Read this project's mission stores, one registry lock at a time."""
        roots = []
        try:
            roots.extend(admission.known_stores(project))
        except (OSError, ValueError):
            pass
        identity = os.path.normcase(os.path.realpath(self.root))
        if all(os.path.normcase(os.path.realpath(root)) != identity for root in roots):
            roots.append(self.root)
        found, seen = [], set()
        for root in roots:
            marker = os.path.normcase(os.path.realpath(root))
            if marker in seen:
                continue
            seen.add(marker)
            other = self if marker == identity else type(self)(root, machine=self.machine, create=False)
            try:
                found.extend(other.list(metadata=True))
            except (OSError, ValueError):
                continue
        return found

    def inspect_records(self, *, required=False, key=None):
        """Read the atomic worker index without reconciling or creating files."""
        jobs = self._read(required=required)["jobs"]
        if key is None:
            return list(jobs.values())
        return [self._hydrate(jobs[key])] if key in jobs else []

    def release_reservation(self, key, token, inspect):
        """Revoke the worker and publish the terminal result in one registry write."""
        with self._lock():
            state = self._read(required=True)
            job = self._owned(state, key, token, hydrate=False)
            prior = job.get("resultRef")
            self._hydrate(job)
            if job["status"] in TERMINAL:
                return copy.deepcopy(job)
            result = inspect(job)
            if "result" in job:
                result["previousResultRef"] = prior or self._write_payload(job["result"], MAX_RESULT_BYTES)
            canonical(result)
            previous, route = job["status"], job.get("route")
            job.pop("resultRef", None)
            job.update(status="failed", cancelRequested=True, result=result, updatedAt=now())
            self._drop_active(state, previous, route, "failed")
            return self._hydrate(copy.deepcopy(job))

    def cancel(self, key, token):
        """Request cancellation; the execution supervisor must stop/reap first."""
        with self._lock():
            state = self._read()
            job = self._owned(state, key, token, hydrate=False)
            if job["status"] not in TERMINAL:
                job.update(cancelRequested=True, updatedAt=now())
                self._write(state)
            result = copy.deepcopy(job)
        return self._hydrate(result)

    def recover_owner(self, key, token, *, owner_runtime, owner_session):
        """Rebind a resumed mission only after the caller checks its ACTIVE owner.

        This transfers result access, never starts or retries a worker. The
        previous result and attempt identity remain intact.
        """
        if owner_runtime not in routing.RUNTIMES or not isinstance(owner_session, str) or not owner_session.strip():
            raise ValueError("valid resumed mission owner is required")
        with self._lock():
            state = self._read()
            job = self._owned(state, key, token, hydrate=False)
            if job["status"] == "failed" and reservation_released(self._hydrate(copy.deepcopy(job))):
                raise ValueError("released worker reservations cannot be rebound; dispatch a new attempt")
            if "requestRef" in job:
                job["request"] = self._load_request(job)
                job.pop("requestRef")
            job["request"].update(ownerRuntime=owner_runtime, ownerSession=owner_session)
            job["updatedAt"] = now()
            self._write(state)
            result = copy.deepcopy(job)
        return self._hydrate(result)

    def record_quality(self, key, token, *, success, rework):
        """Record one independently checked outcome, once per terminal job."""
        if type(success) is not bool or type(rework) is not int or rework < 0:
            raise ValueError("quality requires boolean success and nonnegative integer rework")
        with self._lock():
            state = self._read()
            job = self._hydrate(copy.deepcopy(self._owned(state, key, token, hydrate=False)))
            if job["status"] not in TERMINAL:
                raise ValueError("quality requires a terminal worker job")
            for field in ("model", "effort"):
                preference = job["route"].get(field)
                observed = job.get("result", {}).get("observed" + field.title())
                if not routing.known_preference(preference) or observed != preference:
                    raise ValueError("quality requires observed model and effort matching the fixed route")
            stored = state["jobs"][key]
            if stored.get("qualityRecorded"):
                raise ValueError("quality was already recorded for this job")
            stored["qualityRecorded"] = True
            identity = {"runtime": job["route"]["runtime"], "role": job["request"]["role"],
                        "condition": job["request"].get("condition", ""), "policy": job["route"].get("policy", ""),
                        "model": job["route"]["model"], "effort": job["route"]["effort"]}
            if self.machine is self:
                row = self._quality_row(state, identity, success, rework)
                self._write(state)
                return row
            self._write(state)
        with self.machine._lock():
            target = self.machine._read()
            row = self._quality_row(target, identity, success, rework)
            self.machine._write(target)
            return row

    def _quality_row(self, state, identity, success, rework):
        row = next((row for row in state["quality"] if all(row[name] == value
                    for name, value in identity.items())), None)
        if row is None:
            row = {**identity, "samples": 0, "successes": 0, "rework": 0}
            state["quality"].append(row)
        row["samples"] += 1
        row["successes"] += int(success)
        row["rework"] += rework
        return copy.deepcopy(row)
