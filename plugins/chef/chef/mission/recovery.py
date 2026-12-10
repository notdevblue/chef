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
from chef.workers.store import Store, TERMINAL

JOB_KEY = re.compile(r"[0-9a-f]{64}")


class RecoveryParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


class DrainUnconfirmed(ValueError):
    """Tracked processes stopped, but no complete CLI drain receipt exists."""

    def __init__(self, evidence):
        super().__init__("worker process-tree drain cannot be established; the reservation is retained")
        self.evidence = evidence


def options(argv):
    parser = RecoveryParser(prog="chef mission recover", allow_abbrev=False)
    parser.add_argument("--runtime", choices=owner_commands.RUNTIMES, required=True)
    parser.add_argument("--project")
    parser.add_argument("--mission", required=True)
    parser.add_argument("--job", help="exact worker key shown by preview")
    parser.add_argument("--session", help="current native coordinator session")
    parser.add_argument("--handoff-from", help="expected old ACTIVE session for pre-handoff recovery")
    parser.add_argument("--confirm-unconfirmed", metavar="FINGERPRINT",
                        help="use the preview fingerprint only after explicit operator approval")
    parser.add_argument("--apply", action="store_true", help="reclaim one reservation without accepting the old result")
    args = parser.parse_args(argv)
    if not mission.valid_mission_id(args.mission):
        raise ValueError("invalid mission id")
    if args.job is not None and not JOB_KEY.fullmatch(args.job):
        raise ValueError("use the exact worker key shown by recovery preview")
    if args.apply and (not args.job or not args.session):
        raise ValueError("recovery apply requires an exact --job and the current --session")
    if args.confirm_unconfirmed is not None and (
            not args.apply or not args.handoff_from or not JOB_KEY.fullmatch(args.confirm_unconfirmed)):
        raise ValueError("--confirm-unconfirmed requires --apply, --handoff-from and the exact preview fingerprint")
    return args


def validate_actor(args, project, active, runtime, caller):
    if (not args.apply or args.runtime != runtime or args.session != caller
            or (args.project is not None and not same_path(args.project, project))
            or active["id"] != args.mission or active["corrupt"]):
        raise ValueError("recovery must match the native caller, project and ACTIVE mission")
    if args.handoff_from:
        if (active["session"] != args.handoff_from or active["session"] == caller
                or active["runtime"] != runtime):
            raise ValueError("handoff recovery must name the previous ACTIVE session in this runtime")
    elif (active["session"], active["runtime"]) != (caller, runtime):
        raise ValueError("recovery requires the current ACTIVE owner or an explicit --handoff-from")


def _scope(job, args, project, active):
    request = job["request"]
    return (request.get("mission") == args.mission and same_path(request.get("project"), project)
            and (not args.handoff_from or (request.get("ownerRuntime"), request.get("ownerSession"))
                 == (active.runtime, args.handoff_from)))


def _records(args, project, active):
    for root, required in admission.known_stores(project).items():
        store = Store(root, create=False)
        for job in store.inspect_records(required=required, key=args.job):
            if _scope(job, args, project, active) and (args.job or job["status"] not in TERMINAL):
                yield store, job


def _marker(directory, name):
    path = directory / name
    if _redirect(path):
        raise ValueError("recovery evidence cannot be a symbolic link or junction")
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


def _redirect(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _release_basis(store, job, active):
    request = job["request"]
    prior_owner = (request.get("ownerRuntime"), request.get("ownerSession")) != (active.runtime, active.session)
    token = job["token"]
    if not re.fullmatch(r"[0-9a-f]{32,64}", token):
        raise ValueError("invalid worker attempt identity")
    directory = store.root / "attempts" / job["key"] / token
    if any(_redirect(path) for path in (directory, directory.parent, directory.parent.parent)):
        raise ValueError("worker attempt path cannot be a symbolic link or junction")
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
            raise ValueError("native host has not confirmed worker collection or drain; the reservation is retained")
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
    if drained is not None and drained != {"schema": 1, "status": "unconfirmed"}:
        raise ValueError("invalid worker process-tree drain record")
    # A started CLI attempt has a supervisor/child identity. Do not relax the
    # checks for unstarted reservations or unidentified/native attempts.
    if job["status"] not in ("running", "needs-inspection") or (launch is None and child is None):
        raise ValueError("worker process-tree drain cannot be established; the reservation is retained")
    raise DrainUnconfirmed({"launch": launch, "child": child, "drain": drained})


def _approval_fingerprint(args, project, adapter_digest, active, store, job, error):
    return owner_commands._digest({
        "schema": 1, "project": os.path.normcase(os.path.realpath(project)),
        "adapter": adapter_digest, "active": active._asdict(), "nextSession": args.session,
        "store": os.path.normcase(os.path.realpath(store.root)), "record": job, "evidence": error.evidence,
    })


def _preview(args, located, adapter, active):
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
                row.update(releasable=False, reason=str(error))
                if (args.handoff_from == active.session and args.session and args.session != active.session
                        and args.runtime == active.runtime):
                    row["operatorOverride"] = {
                        "fingerprint": _approval_fingerprint(
                            args, located.project, owner_commands._digest(adapter), active, store, job, error),
                        "project": located.project,
                        "fromSession": active.session, "toSession": args.session,
                        "effect": "revoke this reservation without confirming drain or accepting its result",
                    }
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
    adapter = configuration.read_adapter(located.adapter_path, args.runtime)
    state = mission.state_dir_of(located.project, adapter)
    active = mission.read_active(state)
    if active.corrupt or active.id != args.mission:
        raise ValueError("recovery requires the specified ACTIVE mission")
    if not args.apply:
        return _preview(args, located, adapter, active)
    proof = owner_commands.consume("recovery", argv, project=located.project,
                                   mission=args.mission, runtime=args.runtime, session=args.session)
    with active_lock(state), FileLock(admission.project_path(located.project), "project recovery", timeout=10):
        fresh = owner_commands._snapshot(os.getcwd(), args.runtime)
        if fresh != {key: proof[key] for key in ("project", "adapter", "active")} or fresh["active"] != active._asdict():
            raise ValueError("ACTIVE or workspace binding changed during recovery; inspect it again")
        records = list(_records(args, located.project, active))
        if len(records) != 1:
            raise ValueError("the exact job must identify one reservation in the authorized workspace and mission")
        store, selected = records[0]

        def inspect(job):
            if not _scope(job, args, located.project, active):
                raise ValueError("worker ownership changed during recovery; inspect it again")
            confirmation = args.confirm_unconfirmed
            try:
                basis = _release_basis(store, job, active)
            except DrainUnconfirmed as error:
                if confirmation is None:
                    raise
                if confirmation != _approval_fingerprint(
                        args, located.project, fresh["adapter"], active, store, job, error):
                    raise ValueError("recovery approval no longer matches the preview; inspect it again") from error
                basis = "operator-approved-unconfirmed-drain"
            else:
                if confirmation is not None:
                    raise ValueError("the reservation can now be recovered normally; preview it again")
            request = job["request"]
            return {"ok": False, "errorCode": "reservation_released",
                    "error": "reservation revoked without accepting its result",
                    "recovery": {"proof": basis, "callerRuntime": args.runtime, "callerSession": args.session,
                                 "active": active._asdict(), "priorStatus": job["status"],
                                 **({"operatorApprovalFingerprint": confirmation, "drainConfirmed": False}
                                    if confirmation is not None else {}),
                                 "ownerRuntime": request["ownerRuntime"], "ownerSession": request["ownerSession"],
                                 "unitContract": request.get("unitContract"),
                                 "beforeFiles": request.get("beforeFiles"),
                                 "files": controller.observed_snapshot(located.project, request["files"])}}

        final = store.release_reservation(selected["key"], selected["token"], inspect)
        result = final.get("result", {})
        return {"mission": active.id, "job": final["key"], "status": final["status"],
                "released": result.get("errorCode") == "reservation_released"}


def main(argv):
    try:
        result = run(options(argv), argv)
    except (OSError, ValueError, RuntimeError, VerificationError, UsageError, mission.GuardOff) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
        return 1
    print(json.dumps(result, ensure_ascii=True))
    return 0
