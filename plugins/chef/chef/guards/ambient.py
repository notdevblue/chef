"""PreToolUse entry for ordinary coordinator shells.

The mission guard stays a separate layer and is not a dependency of this module.
A shell reaches it only when this entry cannot decide the call.
"""

import json
import os
import sys
import time

from chef.guards.adapters import (
    GuardOff,
    find_adapter,
    load_adapter,
    state_dir_of,
    valid_mission_id,
)
from chef.guards.contracts import (
    CORRUPT_ACTIVE,
    GUARDED_TOOLS,
    HEARTBEAT_SECONDS,
    NO_ACTIVE,
    Active,
)
from chef.guards.logging import log_payload
from chef.runtimes.hooks import (
    SharedAllowOnceError,
    input_mapping,
    is_grok_subagent,
    normalize_payload,
    normalize_shared_payload,
    resolved_payload,
)

CONTROL_HINTS = (
    "chef_cli.py", "mission_control.py", "mission_state.py", "worker.py", "han-mission", "chef-mission",
)
_AMBIENT_TOOLS = (*GUARDED_TOOLS, "exec_command", "functions.exec_command", "functions.exec", "exec")


class Handled:
    __slots__ = ("payload", "heartbeat")

    def __init__(self, payload, heartbeat):
        self.payload = payload
        self.heartbeat = heartbeat


def active_path_of(state_dir):
    return os.path.join(state_dir, "ACTIVE")


def read_active(state_dir):
    try:
        with open(active_path_of(state_dir), encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
    except FileNotFoundError:
        return NO_ACTIVE
    except OSError:
        return CORRUPT_ACTIVE
    if text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            return CORRUPT_ACTIVE
        if not isinstance(data, dict):
            return CORRUPT_ACTIVE
        return Active(
            str(data.get("id") or "-"),
            str(data.get("session") or ""),
            str(data.get("openedAt") or ""),
            runtime=str(data.get("runtime") or ""),
        )
    return Active(text.splitlines()[0].strip() if text.strip() else "-", "", "")


def heartbeat(state_dir, payload, now=None):
    # ACTIVE 를 다시 쓰지 않고 mtime 만 갱신. 그 사이 close 로 지워졌으면 utime 이 실패해 되살리지 않음
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return
    active = read_active(state_dir)
    if not active.id or active.corrupt or active.session != session_id:
        return
    path = active_path_of(state_dir)
    now = time.time() if now is None else now
    try:
        if now - os.path.getmtime(path) >= HEARTBEAT_SECONDS:
            os.utime(path, (now, now))
    except OSError:
        pass


def runs_in_other_session(active, payload):
    if is_grok_subagent(payload):
        return False
    session_id = payload.get("session_id")
    if not active.session or not session_id:
        return False
    return active.session != session_id


def participates_in_mission(active, payload):
    session = payload.get("session_id")
    return (
        not active.corrupt
        and valid_mission_id(active.id)
        and bool(active.session)
        and isinstance(session, str)
        and bool(session)
        and not runs_in_other_session(active, payload)
    )


def _ambient_shell(payload):
    """Ordinary shell permission stays with the host on these runtimes."""
    return (
        payload.get("han_runtime") != "hermes"
        and not payload.get("han_hermes_worker")
        and payload.get("tool_name") in _AMBIENT_TOOLS
    )


def heartbeat_simple(payload):
    try:
        located = find_adapter(payload)
        adapter = load_adapter(
            located.adapter_path, runtime=payload.get("han_runtime", "claude"), project=located.project,
        )
        heartbeat(state_dir_of(located.project, adapter), payload)
    except Exception:  # Activity reporting must never decide an ordinary shell call.
        pass


def classify(payload):
    """Return a handled shell, or None when the mission guard must run."""
    if payload.get("han_worker") or payload.get("han_hermes_worker"):
        return None
    if os.environ.get("CHEF_WORKER_CONTEXT") or os.environ.get("CHEF_HERMES_WORKER"):
        return None
    if not _ambient_shell(payload):
        return None
    try:
        normalized = normalize_shared_payload(payload)
    except SharedAllowOnceError:
        return Handled(payload, False)
    if normalized.get("han_worker") or normalized.get("han_hermes_worker"):
        return None
    normalized = resolved_payload(normalized)
    if normalized.get("han_origin_cwd"):
        return None
    if normalized.get("tool_name") not in GUARDED_TOOLS:
        return None
    command = input_mapping(normalized).get("command")
    if not isinstance(command, str):
        return Handled(normalized, False)
    if any(name in command.casefold() for name in CONTROL_HINTS):
        return None
    return Handled(normalized, True)


def run(runtime=""):
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        payload = payload if isinstance(payload, dict) else {}
        payload = normalize_payload(payload, runtime)
        log_payload(payload)
        handled = classify(payload)
        if handled is not None:
            if handled.heartbeat:
                heartbeat_simple(handled.payload)
            return 0
        from chef.guards.mission import decide, render_output

        outcome = decide(payload)
        if payload.get("han_worker"):
            from chef.workers.context import acknowledge

            acknowledge(payload, outcome.deny)
        if payload.get("han_hermes_worker"):
            from chef.runtimes.hermes.workers import acknowledge_guard

            acknowledge_guard(payload, outcome.deny)
    except GuardOff as error:
        from chef.guards.mission import Outcome, render_output

        worker = os.environ.get("CHEF_HERMES_WORKER") or os.environ.get("CHEF_WORKER_CONTEXT")
        outcome = Outcome(deny=f"Chef 워커 가드 확인 실패: {error}") if worker else Outcome(messages=[f"미션 가드 꺼짐: {error}"])
    except Exception as error:  # 가드 오류로 도구를 막지 않음
        from chef.guards.mission import Outcome, render_output

        worker = os.environ.get("CHEF_HERMES_WORKER") or os.environ.get("CHEF_WORKER_CONTEXT")
        text = f"Chef 워커 가드 확인 실패: {error}" if worker else f"미션 가드 꺼짐: 내부 오류 ({error})"
        outcome = Outcome(deny=text) if worker else Outcome(messages=[text])
    output = render_output(outcome)
    if output:
        sys.stdout.write(json.dumps(output, ensure_ascii=True))
        sys.stdout.flush()
    return 0


def main(runtime=""):
    return run(runtime)
