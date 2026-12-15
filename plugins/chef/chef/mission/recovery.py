"""Reclaim a reservation under ACTIVE without adopting the worker result."""

import argparse
import json
import os
import re
from pathlib import Path

from chef.cli.mission_entry import active_lock
from chef.guards import mission
from chef.infrastructure import configuration
from chef.infrastructure.errors import UsageError
from chef.infrastructure.locking import FileLock
from chef.infrastructure.paths import same_path
from chef.mission import owner_commands
from chef.verification.contracts import VerificationError
from chef.verification.execution import process_owner_alive
from chef.workers import admission, controller
from chef.workers.store import Store, TERMINAL, machine_directory

JOB_KEY = re.compile(r"[0-9a-f]{64}")
# A takeover drops the lease and the claim that the old result was accepted.
# It does not delete the reservation record, move ACTIVE, edit the unit row,
# revert workspace files, or discard the previous result payload.
DISCARDED = ("reservationLease", "resultAcceptance")
KEPT = ("reservationRecord", "activeOwner", "unitState", "workspaceChanges", "previousResult")


class RecoveryParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


class DrainUnconfirmed(ValueError):
    """Tracked processes are dead, but the supervisor never confirmed drain or collection."""

    def __init__(self, kind):
        self.kind = kind
        if kind == "native-uncollected":
            message = "native host has not confirmed worker collection or drain; the reservation is retained"
        else:
            message = "worker process-tree drain cannot be established; the reservation is retained"
        super().__init__(message)


def options(argv):
    parser = RecoveryParser(prog="chef mission recover", allow_abbrev=False)
    parser.add_argument("--runtime", choices=owner_commands.RUNTIMES, required=True)
    parser.add_argument("--project")
    parser.add_argument("--mission", required=True)
    parser.add_argument("--job", help="exact worker key shown by preview")
    parser.add_argument("--session", help="current native coordinator session")
    parser.add_argument("--handoff-from", help="current ACTIVE session being taken over, any runtime")
    parser.add_argument("--force-takeover", action="store_true",
                        help="release one stopped reservation whose drain receipt is missing")
    parser.add_argument("--apply", action="store_true", help="reclaim one reservation without accepting the old result")
    args = parser.parse_args(argv)
    if not mission.valid_mission_id(args.mission):
        raise ValueError("invalid mission id")
    if args.job is not None and not JOB_KEY.fullmatch(args.job):
        raise ValueError("use the exact worker key shown by recovery preview")
    if args.apply and (not args.job or not args.session):
        raise ValueError("recovery apply requires an exact --job and the current --session")
    if args.force_takeover and not args.apply:
        raise ValueError("--force-takeover requires --apply")
    return args


def validate_actor(args, project, active, runtime, caller):
    if (not args.apply or args.runtime != runtime or args.session != caller
            or (args.project is not None and not same_path(args.project, project))
            or active["id"] != args.mission or active["corrupt"]):
        raise ValueError("recovery must match the native caller, project and ACTIVE mission")
    if args.handoff_from:
        # Runtime is not authority. The caller names the ACTIVE session it is
        # taking over; that session may belong to Claude, Codex, or Grok.
        if active["session"] != args.handoff_from or active["session"] == caller:
            raise ValueError("handoff recovery must name the previous ACTIVE session from a different session")
    elif (active["session"], active["runtime"]) != (caller, runtime):
        raise ValueError("recovery requires the current ACTIVE owner or an explicit --handoff-from")


def _scope(job, args, project, active):
    request = job["request"]
    return (request.get("mission") == args.mission and same_path(request.get("project"), project)
            and (not args.handoff_from or (request.get("ownerRuntime"), request.get("ownerSession"))
                 == (active.runtime, args.handoff_from)))


def _open(root):
    root = Path(root)
    if root.absolute() == machine_directory():
        return Store(root, create=False)
    return Store(root, create=False, machine=Store(machine_directory(), create=False))


def _records(args, project, active):
    for root, required in admission.known_stores(project).items():
        store = _open(root)
        for job in store.inspect_records(required=required, key=args.job):
            if _scope(job, args, project, active) and (args.job or job["status"] not in TERMINAL):
                yield store, job


def _marker(directory, name):
    path = directory / name
    if path.is_symlink():
        raise ValueError("recovery evidence cannot be a symbolic link")
    try:
        with path.open("rb") as source:
            raw = source.read(4 * 1024 * 1024 + 1)
    except FileNotFoundError:
        return None
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError("recovery evidence exceeds its size limit")
    marker = json.loads(raw)
    if not isinstance(marker, dict):
        raise ValueError("invalid recovery evidence")
    return marker


def _release_basis(store, job, active):
    request = job["request"]
    prior_owner = (request.get("ownerRuntime"), request.get("ownerSession")) != (active.runtime, active.session)
    token = job["token"]
    if not re.fullmatch(r"[0-9a-f]{32,64}", token):
        raise ValueError("invalid worker attempt identity")
    directory = store.root / "attempts" / job["key"] / token
    if any(path.is_symlink() for path in (directory, directory.parent, directory.parent.parent)):
        raise ValueError("worker attempt path cannot be a symbolic link")
    launch = _marker(directory, "launch.json")
    child = _marker(directory, "child.json")
    tracked = [("worker launch", launch), ("worker child", child)]
    # A reserved job's PID belongs to the CLI that registered it, not a
    # running worker. A claimed supervisor and explicit children still matter.
    if not prior_owner or job["status"] == "running":
        tracked.insert(0, ("worker registry", job))
    for label, process in tracked:
        if process is not None and process_owner_alive(process):
            raise ValueError(label + " process is still alive")
    if prior_owner:
        # Workspace and mission are matched under the ACTIVE lock. The old
        # session already fails the mission guard and cannot authorize writes.
        # No second host receipt is needed to revoke that stale reservation.
        return "active-owner-reclaim"
    if _marker(directory, "native.json") is not None:
        collected = _marker(directory, "native-collected.json")
        if collected is None or set(collected) != {"evidence", "files", "after"}:
            raise DrainUnconfirmed("native-uncollected")
        return "native-host-collected"
    drained = _marker(directory, "execution-drain.json")
    if drained == {"schema": 1, "status": "drained"}:
        return "contained-execution-drained"
    # Older bundles did not emit a drain marker. This controller-generated
    # exception was emitted after the contained CLI returned (not on timeout,
    # process loss, or an arbitrary worker-reported failure).
    if (drained is None and launch is not None and child is not None
            and job["status"] == "needs-inspection"
            and job.get("result") == {"ok": False, "error": "worker implementation changed during execution"}):
        return "legacy-post-execution-check"
    # The receipt is written only by the supervisor after its CLI returns.
    # A dead owner session can never write it. Missing or still-unconfirmed
    # evidence is not the same as a live process, and it is not an invalid record.
    if drained not in (None, {"schema": 1, "status": "unconfirmed"}):
        raise ValueError("invalid worker process-tree drain record")
    raise DrainUnconfirmed("unconfirmed-drain")


def _basis(store, job, active, *, force, allow_proven):
    try:
        basis = _release_basis(store, job, active)
    except DrainUnconfirmed:
        if not force:
            raise
        return "operator-force-takeover", False
    if force and not allow_proven:
        raise ValueError("the reservation can be recovered without --force-takeover; preview it again")
    confirmed = basis in ("contained-execution-drained", "native-host-collected", "legacy-post-execution-check")
    return basis, confirmed


def _effect(project, active, caller_runtime, caller_session, basis, drain_confirmed):
    def inspect(job):
        request = job["request"]
        if (request.get("mission") != active.id or not same_path(request.get("project"), project)
                or job["status"] in TERMINAL):
            raise ValueError("worker ownership changed during recovery; inspect it again")
        return {"ok": False, "errorCode": "reservation_released",
                "error": "reservation revoked without accepting its result",
                "recovery": {"proof": basis, "callerRuntime": caller_runtime, "callerSession": caller_session,
                             "active": active._asdict(), "priorStatus": job["status"],
                             "ownerRuntime": request["ownerRuntime"], "ownerSession": request["ownerSession"],
                             "unitContract": request.get("unitContract"),
                             "beforeFiles": request.get("beforeFiles"),
                             "files": controller.observed_snapshot(project, request["files"]),
                             "discarded": list(DISCARDED), "kept": list(KEPT),
                             "drainConfirmed": drain_confirmed}}

    return inspect


def _preview(args, located, active):
    rows = []
    for store, job in _records(args, located.project, active):
        request = job["request"]
        row = {"job": job["key"], "unit": request["unit"], "role": request["role"], "status": job["status"],
               "ownerRuntime": request["ownerRuntime"], "ownerSession": request["ownerSession"],
               "files": request["files"]}
        if args.job and job["status"] not in TERMINAL:
            try:
                row.update(releasable=True, proof=_release_basis(store, job, active))
            except DrainUnconfirmed as error:
                row.update(releasable=False, forceTakeover=True, reason=str(error))
            except (OSError, ValueError, VerificationError) as error:
                row.update(releasable=False, reason=str(error))
        rows.append(row)
    result = {"mission": active.id, "active": active._asdict(), "jobs": rows,
              "nativeActivityPending": admission.activity_busy(located.project)}
    if result["nativeActivityPending"]:
        result["nativeActivityReason"] = "native host activity is not a worker reservation and requires a trusted drain acknowledgement"
    return result


def run(args, argv):
    located = configuration.locate(args.project, args.runtime)
    adapter = configuration.read_adapter(located.adapter_path, args.runtime, project=located.project)
    state = mission.state_dir_of(located.project, adapter)
    active = mission.read_active(state)
    if active.corrupt or active.id != args.mission:
        raise ValueError("recovery requires the specified ACTIVE mission")
    if not args.apply:
        return _preview(args, located, active)
    proof = owner_commands.consume("recovery", argv, project=located.project,
                                   mission=args.mission, runtime=args.runtime, session=args.session)
    with active_lock(state), FileLock(admission.project_path(located.project), "project recovery", timeout=10):
        fresh = owner_commands._snapshot(os.getcwd(), args.runtime, allow_other_runtime=True)
        if fresh != {key: proof[key] for key in ("project", "adapter", "active")} or fresh["active"] != active._asdict():
            raise ValueError("ACTIVE or workspace binding changed during recovery; inspect it again")
        records = list(_records(args, located.project, active))
        if len(records) != 1:
            raise ValueError("the exact job must identify one reservation in the authorized workspace and mission")
        store, selected = records[0]

        def inspect(job):
            if not _scope(job, args, located.project, active):
                raise ValueError("worker ownership changed during recovery; inspect it again")
            basis, confirmed = _basis(store, job, active, force=args.force_takeover, allow_proven=False)
            return _effect(located.project, active, args.runtime, args.session, basis, confirmed)(job)

        final = store.release_reservation(selected["key"], selected["token"], inspect)
        result = final.get("result", {})
        return {"mission": active.id, "job": final["key"], "status": final["status"],
                "released": result.get("errorCode") == "reservation_released"}


def _mission_jobs(project, active):
    for root, required in admission.known_stores(project).items():
        store = _open(root)
        try:
            records = store.inspect_records(required=required)
        except (OSError, ValueError):
            continue
        for job in records:
            request = job.get("request") or {}
            if (job.get("status") not in TERMINAL and request.get("mission") == active.id
                    and same_path(request.get("project"), project)):
                yield store, job


def release_abandoned(project, active, caller_runtime, caller_session):
    """Release this mission's stopped reservations, including ones with no drain receipt.

    Live tracked processes stay reserved. ACTIVE, unit rows, and workspace bytes
    are not modified. A worker context cannot call this.
    """
    if os.environ.get("CHEF_WORKER_CONTEXT") or os.environ.get("CHEF_HERMES_WORKER"):
        raise ValueError("a worker cannot take over a mission reservation")
    located = configuration.locate(project, caller_runtime)
    adapter = configuration.read_adapter(located.adapter_path, caller_runtime, project=located.project)
    state = mission.state_dir_of(located.project, adapter)
    released = []
    with active_lock(state), FileLock(admission.project_path(located.project), "project recovery", timeout=10):
        current = mission.read_active(state)
        if current != active or current.corrupt or current.id != active.id:
            raise ValueError("ACTIVE changed during takeover; inspect it again")
        for store, job in _mission_jobs(located.project, current):
            def inspect(current_job, store=store):
                basis, confirmed = _basis(store, current_job, current, force=True, allow_proven=True)
                return _effect(located.project, current, caller_runtime, caller_session, basis, confirmed)(current_job)

            try:
                final = store.release_reservation(job["key"], job["token"], inspect)
            except (OSError, ValueError, VerificationError):
                continue
            if (final.get("result") or {}).get("errorCode") == "reservation_released":
                released.append(final["key"])
    return released


def main(argv):
    try:
        result = run(options(argv), argv)
    except (OSError, ValueError, RuntimeError, VerificationError, UsageError, mission.GuardOff) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
        return 1
    print(json.dumps(result, ensure_ascii=True))
    return 0
