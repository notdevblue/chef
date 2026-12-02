"""Independent checks reuse real evidence without weakening the default chain."""

import json
import sys

from chef.mission import state
from tests.integration.mission.test_verification import mission, verify, receipt_data, save_plan


def test_independent_step_reuses_after_unrelated_source_change(mission):
    root, folder, plan = mission
    (root / "other.txt").write_text("fixed", encoding="utf-8")
    (root / "independent.py").write_text(
        "from pathlib import Path\np=Path('independent_runs')\np.write_text(p.read_text()+'x' if p.exists() else 'x')\n",
        encoding="utf-8")
    plan.update(inputs=["src.py", "other.txt"], commands=[
        {"id": "main", "argv": [sys.executable, "check.py"], "inputs": ["src.py"], "outputs": [], "reusable": True},
        {"id": "other", "argv": [sys.executable, "independent.py"], "inputs": ["other.txt"],
         "outputs": [], "reusable": True, "independent": True}])
    save_plan(mission)
    assert verify(mission)[0] == 0
    (root / "src.py").write_text("changed", encoding="utf-8")
    code, path = verify(mission)
    assert code == 0
    receipt = receipt_data(path)
    assert receipt["executionCounts"] == {"executed": 1, "reused": 1}
    assert (root / "runs").read_text() == "xx"
    assert (root / "independent_runs").read_text() == "x"
    # Display text does not mutate an approved completion condition or its receipt.
    assert state.main(["unit", "note", "M1", "--text", "Check completed", "--expect-sha256", "missing"]) == 0
    assert verify(mission) == (0, path)
