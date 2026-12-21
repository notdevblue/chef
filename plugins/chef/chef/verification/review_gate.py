"""Stop another review round after three failed reviews until a question is recorded."""

from pathlib import Path

from chef.verification.contracts import PASSING_REVIEW_STATUSES, VerificationError


def failed_rounds(history):
    count = 0
    for _, review in history:
        if review.get("status") in PASSING_REVIEW_STATUSES:
            break
        count += 1
    return count


def question_after(folder, stamp):
    directory = Path(folder) / "questions"
    if not directory.is_dir():
        return False
    for path in directory.glob("*.json"):
        if path.stat().st_mtime > stamp:
            return True
    return False


def require_followup_question(folder, history):
    if failed_rounds(history) < 3:
        return
    latest = Path(history[0][0])
    if question_after(folder, latest.stat().st_mtime):
        return
    raise VerificationError("리뷰 3회 실패 뒤에는 사용자 질문 기록이 있어야 다시 검토할 수 있음")
