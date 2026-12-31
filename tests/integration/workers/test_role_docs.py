"""Read-only dispatch binds the unit task contract before role compilation."""
import json
from pathlib import Path

from chef.health import service as health
from chef.infrastructure import user_config
from chef.mission.contracts import UNIT_HEADER
from chef.workers import controller, dispatch
from chef.workers.store import Store
from tests.paths import PLUGIN_ROOT
from tests.support import isolate


def write_role(path, marker):
    path.write_text(
        'model = "inherit"\nmodel_reasoning_effort = "inherit"\n'
        f'developer_instructions = "{marker}"\n',
        encoding="utf-8",
    )
    return path


def make_project(tmp_path, monkeypatch, *, docs=None, files='["orchard.txt"]', unit_file="orchard.txt", cap=None):
    isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "home/config.json")
    monkeypatch.setenv("CHEF_WORKERS_HOME", str(tmp_path / "workers"))
    monkeypatch.delenv("CHEF_WORKERS_MODE", raising=False)
    root = tmp_path / "orchard"
    folder = root / "state/sample"
    folder.mkdir(parents=True)
    adapter_dir = root / ".claude/orchestrator"
    adapter_dir.mkdir(parents=True)
    reader = write_role(tmp_path / "orchard-reader.toml", "ORCHARD-READER-RULE")
    reviewer = write_role(tmp_path / "orchard-reviewer.toml", "ORCHARD-REVIEW-RULE")
    payload = {
        "schema": 1,
        "paths": {"stateDir": "state"},
        "roles": {"research": "chef:researcher", "review": "chef:code-reviewer"},
        "taskContracts": {"grove": {
            "roles": {"research": "orchard-reader", "review": "orchard-reviewer", "implementSmall": "orchard-reader"},
            "allowedPaths": [unit_file, "state/sample/**", "tests/**"],
            **({"requiredDocs": docs} if docs is not None else {}),
        }},
        "workers": {"roleDefinitions": {"codex": {
            "orchard-reader": str(reader), "orchard-reviewer": str(reviewer),
        }}},
        **({"requiredDocsCap": cap} if cap is not None else {}),
    }
    (adapter_dir / "adapter.json").write_text(json.dumps(payload), encoding="utf-8")
    (folder / "mission.md").write_text("# Fictional orchard mission", encoding="utf-8")
    (folder / "spec.md").write_text("# Spec\n\nCount ripe apples.\n", encoding="utf-8")
    row = dict.fromkeys(UNIT_HEADER, "sample")
    row.update(id="R1", files=files, goal="Read the fruit count", timebox="10", status="doing", docs="")
    (folder / "units.tsv").write_text(
        "\t".join(UNIT_HEADER) + "\n" + "\t".join(row[key] for key in UNIT_HEADER) + "\n", encoding="utf-8")
    (root / "orchard.txt").write_text("three apples\n", encoding="utf-8")
    (root / "state/ACTIVE").write_text(
        json.dumps({"id": "sample", "session": "owner", "runtime": "codex"}), encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setattr(controller.backends, "candidates", lambda adapter, cwd, role, **kwargs: [
        {"runtime": "codex", "available": True, "roles": [role], "tools": ["Read", "Grep", "Glob", "Bash"]}])
    return root, Store(tmp_path / "workers")


def request(root, role, request_id):
    value = {"requestId": request_id, "project": str(root), "ownerRuntime": "codex", "ownerSession": "owner",
             "mission": "sample", "unit": "R1", "role": role, "prompt": "Inspect the assigned fictional file.",
             "inputPaths": ["orchard.txt"], "hostTools": ["Read"],
             "hostRoles": ["orchard-reader" if role == "researcher" else "orchard-reviewer"]}
    if role == "code-reviewer":
        value["reviewKind"] = "unit"
        value["inputPaths"] = ["state/sample/spec.md"]
    return value


def frozen_text(store, job, role):
    record = store.get(job["key"])
    path = Path(record["request"]["resolvedRoleDefinitions"]["codex"][role])
    return path.read_text(encoding="utf-8"), record["request"]


def test_read_only_dispatch_compiles_the_unit_task_role_definition(tmp_path, monkeypatch):
    root, store = make_project(
        tmp_path, monkeypatch, files='["state/sample/spec.md"]', unit_file="state/sample/spec.md")
    warmed = request(root, "code-reviewer", "warm-1")
    for _ in range(4):
        if health.run(str(root), "codex", repair=True, request=warmed,
                      workers_root=store.machine.root).get("status") == "healthy":
            break
    job = controller.dispatch(request(root, "code-reviewer", "review-1"), store=store, launch=lambda *args: None)
    text, saved = frozen_text(store, job, "code-reviewer")
    assert saved["actualRole"] == "orchard-reviewer"
    assert saved.get("taskKind") == "grove"
    assert "ORCHARD-REVIEW-RULE" in text
    generic = (PLUGIN_ROOT / "codex/agents/chef-code-reviewer.toml").read_text(encoding="utf-8")
    assert "ORCHARD-REVIEW-RULE" not in generic
    calls = []
    original = controller.health.run

    def counted(*args, **kwargs):
        calls.append(kwargs.get("request"))
        return original(*args, **kwargs)

    monkeypatch.setattr(controller.health, "run", counted)
    again = controller.dispatch(request(root, "code-reviewer", "review-2"), store=store, launch=lambda *args: None)
    assert len(calls) == 1 and calls[0].get("taskKind") == "grove"
    assert frozen_text(store, again, "code-reviewer")[0].count("ORCHARD-REVIEW-RULE") == 1


def test_required_docs_are_inlined_and_over_cap_dispatch_fails(tmp_path, monkeypatch):
    outside = tmp_path / "guides"
    outside.mkdir()
    guide = outside / "grove.md"
    guide.write_text("Keep every crate label on the north wall.\n", encoding="utf-8")
    north = outside / "north.md"
    north.write_text("North crates stay labeled.\n", encoding="utf-8")
    long_doc = outside / "long.md"
    long_doc.write_text("RULE " + ("orchard " * 4000), encoding="utf-8")
    (tmp_path / "orchard" / "tests").mkdir(parents=True)
    (tmp_path / "orchard" / "tests/test_crates.py").write_text("def test_crates():\n    assert True\n", encoding="utf-8")
    root, store = make_project(
        tmp_path, monkeypatch, docs={"*": [str(guide)], "north": [str(north)]},
        files='["tests/test_crates.py"]', unit_file="tests/test_crates.py")
    units = root / "state/sample/units.tsv"
    units.write_text(units.read_text(encoding="utf-8").replace("\tdoing\t\n", "\tdoing\tnorth\n"), encoding="utf-8")
    (root / "state/sample/spec.md").write_text(
        "# Spec\n\n## Shared constraints\n\nCount only labeled crates.\n\n"
        "## R1\n\nRead the crate test.\n\n## R2\n\nIgnore the south wall.\n",
        encoding="utf-8")
    health.run(str(root), "codex", repair=True, request=request(root, "researcher", "warm-docs"),
               workers_root=store.machine.root)
    reader = controller.dispatch(request(root, "researcher", "docs-1"), store=store, launch=lambda *args: None)
    prompt = store.get(reader["key"])["request"]["prompt"]
    brief_at = prompt.find("Inspect the assigned fictional file.")
    assert prompt.find("Keep every crate label on the north wall.") < brief_at
    assert prompt.find("North crates stay labeled.") < brief_at
    assert "Read the crate test." in prompt and "Count only labeled crates." in prompt
    assert "Ignore the south wall." not in prompt
    assert str(root / "state/sample/spec.md") in prompt
    units.write_text(units.read_text(encoding="utf-8").replace(
        '["tests/test_crates.py"]', '["state/sample/spec.md"]'), encoding="utf-8")
    review = controller.dispatch(request(root, "code-reviewer", "docs-2"), store=store, launch=lambda *args: None)
    review_prompt = store.get(review["key"])["request"]["prompt"]
    assert review_prompt.find("Keep every crate label on the north wall.") < review_prompt.find("Inspect the assigned fictional file.")
    text, saved = frozen_text(store, review, "code-reviewer")
    assert saved["actualRole"] == "orchard-reviewer"
    assert "ORCHARD-REVIEW-RULE" in text
    capped, capped_store = make_project(
        tmp_path / "cap", monkeypatch, docs={"*": [str(long_doc)]}, cap=100,
        files='["tests/test_crates.py"]', unit_file="tests/test_crates.py")
    warned = health.run(str(capped), "codex", repair=True, request=request(capped, "researcher", "warm-cap"),
                        workers_root=capped_store.machine.root)
    assert any(row.get("level") == "WARN" and str(long_doc) in row.get("text", "") for row in warned.get("checks", []))
    try:
        controller.dispatch(request(capped, "researcher", "docs-cap"), store=capped_store, launch=lambda *args: None)
    except ValueError as error:
        assert str(long_doc) in str(error)
        from chef.workers.cli import error_payload
        payload = error_payload(error)
        assert payload.get("errorCode") == "required_docs_cap"
        assert payload.get("next") == dispatch.command(
            ["health", "--runtime", "codex", "--project", str(capped)], "codex")
    else:
        raise AssertionError("over-cap required docs must fail dispatch")


def test_health_caps_required_docs_by_dispatch_selection(tmp_path, monkeypatch):
    outside = tmp_path / "guides"
    outside.mkdir()
    shared = outside / "shared.md"
    shared.write_text("S" * 10, encoding="utf-8")
    north = outside / "north.md"
    north.write_text("N" * 10, encoding="utf-8")
    south = outside / "south.md"
    south.write_text("U" * 80, encoding="utf-8")
    (tmp_path / "orchard" / "tests").mkdir(parents=True)
    (tmp_path / "orchard" / "tests/test_crates.py").write_text("def test_crates():\n    assert True\n", encoding="utf-8")
    root, store = make_project(
        tmp_path, monkeypatch, docs={"*": [str(shared)], "north": [str(north)], "south": [str(south)]},
        cap=50, files='["tests/test_crates.py"]', unit_file="tests/test_crates.py")
    units = root / "state/sample/units.tsv"
    units.write_text(units.read_text(encoding="utf-8").replace("\tdoing\t\n", "\tdoing\tnorth\n"), encoding="utf-8")
    health.run(str(root), "codex", repair=True, request=request(root, "researcher", "warm-north"),
               workers_root=store.machine.root)
    reader = controller.dispatch(request(root, "researcher", "docs-north"), store=store, launch=lambda *args: None)
    prompt = store.get(reader["key"])["request"]["prompt"]
    assert "S" * 10 in prompt and "N" * 10 in prompt and "U" * 80 not in prompt
    warned = health.run(str(root), "codex", repair=True, request=request(root, "researcher", "warm-combo"),
                        workers_root=store.machine.root)
    texts = [row.get("text", "") for row in warned.get("checks", []) if row.get("level") == "WARN"]
    assert any(str(south) in text and ("south" in text or str(shared) in text) for text in texts)
    units.write_text(units.read_text(encoding="utf-8").replace("\tdoing\tnorth\n", "\tdoing\t\n"), encoding="utf-8")
    try:
        controller.dispatch(request(root, "researcher", "docs-all"), store=store, launch=lambda *args: None)
    except ValueError as error:
        from chef.workers.cli import error_payload
        payload = error_payload(error)
        assert payload.get("errorCode") == "required_docs_cap"
        assert payload.get("next") == dispatch.command(
            ["health", "--runtime", "codex", "--project", str(root)], "codex")
    else:
        raise AssertionError("no-docs selection must fail when every declared key is inlined")


def test_plain_new_file_scope_binds_the_researcher_contract_and_brief(tmp_path, monkeypatch):
    note = "docs/U1-notes.md"
    root, store = make_project(tmp_path, monkeypatch, files=note, unit_file=note)
    (root / "docs").mkdir()
    units = root / "state/sample/units.tsv"
    text = units.read_text(encoding="utf-8")
    units.write_text(text.replace("\t" + note + "\tsample\t", "\t" + note + "\tRecord the fruit count\t"), encoding="utf-8")
    health.run(str(root), "codex", repair=True, request=request(root, "researcher", "warm-plain"),
               workers_root=store.machine.root)
    job = controller.dispatch(request(root, "researcher", "plain-1"), store=store, launch=lambda *args: None)
    saved = store.get(job["key"])["request"]
    assert saved.get("taskKind") == "grove"
    assert saved["actualRole"] == "orchard-reader"
    prompt = saved["prompt"]
    assert "Read the fruit count" in prompt and "Record the fruit count" in prompt
    units.write_text(units.read_text(encoding="utf-8").replace(note, "notes and documentation"), encoding="utf-8")
    try:
        controller.dispatch(request(root, "researcher", "plain-2"), store=store, launch=lambda *args: None)
    except ValueError:
        pass
    else:
        raise AssertionError("unparsed unit files must not drop the task contract silently")
