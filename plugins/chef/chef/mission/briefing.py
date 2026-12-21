"""Concise mission pointers for resume and context."""

import json
from pathlib import Path

from chef.mission.contracts import LEDGER_FILE, LEDGER_HEADER, StateError
from chef.mission.storage import read_table
from chef.verification.contracts import VerificationError
from chef.verification.receipts import validate_receipt


def snapshot(ctx, rows):
    doing = [row["id"] for row in rows if row["status"] == "doing"]
    held = []
    stale = []
    try:
        ledger = read_table(ctx.path(LEDGER_FILE), LEDGER_HEADER)
    except (OSError, StateError):
        ledger = []
    latest = {row["unit"]: row for row in ledger}
    failure = ""
    for row in reversed(ledger):
        if row["status"] in ("fail", "blocked", "retry"):
            failure = f"{row['unit']} {row['status']} {row['evidence']}"[:160]
            break
    for row in rows:
        if row["status"] == "held":
            reason = (latest.get(row["id"]) or {}).get("evidence") or row["goal"]
            held.append({"id": row["id"], "reason": str(reason)[:120]})
        pointer = Path(ctx.folder) / "verification" / f"{row['id']}.latest.json"
        if not pointer.is_file():
            continue
        try:
            receipt = json.loads(Path(json.loads(pointer.read_text(encoding="utf-8"))["receipt"]).read_text(encoding="utf-8"))
            validate_receipt(ctx.project, ctx.folder, row["id"], receipt, settings=ctx.adapter.get("verify") or {})
        except (OSError, ValueError, KeyError, TypeError, VerificationError):
            stale.append(row["id"])
    data = {"doing": doing, "held": held, "failure": failure, "staleReceipts": stale}
    lines = []
    if doing:
        lines.append("doing: " + ", ".join(doing))
    if failure:
        lines.append("last failure: " + failure)
    if stale:
        lines.append("stale receipts: " + ", ".join(stale))
    if held:
        lines.append("held: " + "; ".join(f"{item['id']} {item['reason']}" for item in held))
    return lines, data
