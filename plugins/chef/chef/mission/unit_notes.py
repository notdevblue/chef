"""Non-authoritative display notes kept outside the versioned execution contract."""

from chef.mission.contracts import StateError, UNIT_ID
from chef.mission.storage import write_text
from chef.verification.contracts import file_hash
from chef.verification.references import resolve_path


def update(folder, row, text, expected):
    if not UNIT_ID.fullmatch(row["id"]):
        raise StateError("invalid unit note id")
    if not isinstance(text, str) or not text.strip() or len(text) > 4000 or "\x00" in text:
        raise StateError("unit note needs 1..4000 characters")
    path = resolve_path(folder, f"details/unit-notes/{row['id']}.txt")
    actual = file_hash(path) if path.exists() else "missing"
    if actual != expected:
        raise StateError("unit note changed; inspect its current hash before replacing it")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, text + "\n")
    return {"path": str(path), "sha256": file_hash(path), "executionContractChanged": False,
            "authority": "display-only", "approvalChanged": False}
