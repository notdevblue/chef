"""Grok doctor checks follow Grok's installed plugin, not the copy running doctor."""
import json
from pathlib import Path
from types import SimpleNamespace

from chef.cli import doctor
from chef.cli import grok_doctor

from tests.support import scenario


def test_grok_checks_follow_the_installed_plugin(tmp_path, monkeypatch):
    state = {"listed": [], "inspection": {}, "list_code": 0}

    def run(argv, **kwargs):
        args = list(argv)[1:]
        if args == ["--version"]:
            return SimpleNamespace(returncode=0, stdout="grok 1\n", stderr="")
        if args == ["inspect", "--json"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps(state["inspection"]), stderr="")
        if args == ["plugin", "list", "--json"]:
            code = state["list_code"]
            payload = "" if code else json.dumps(state["listed"])
            return SimpleNamespace(returncode=code, stdout=payload, stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="")

    monkeypatch.setattr(grok_doctor.shutil, "which", lambda command: "/usr/bin/grok" if command == "grok" else None)
    monkeypatch.setattr(grok_doctor.subprocess, "run", run)
    running_root = Path(doctor.PLUGIN)
    running = json.loads((running_root / ".grok-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    installed = tmp_path / "grok-plugin"
    other = tmp_path / "other-copy"
    skill_root = running_root / "grok" / "skills"
    skills = [{"name": path.name} for path in skill_root.iterdir() if (path / "SKILL.md").is_file()
              and path.name not in {"chef-watch", "chef-handoff"}]

    def agent_rows(root, roles=None):
        chosen = doctor.GROK_NATIVE_ROLES if roles is None else roles
        return [{"name": f"chef:{role}", "source": {"path": str(Path(root) / "grok" / "agents" / f"{role}.md")}}
                for role in chosen]

    def inspection(root, *, enabled=True, roles=None):
        return {"skills": skills, "plugins": [{"name": "chef", "path": str(root), "enabled": enabled}],
                "agents": agent_rows(root, roles), "hooks": [], "projectTrusted": True}

    def plugin(root, version=running, **extra):
        row = {"name": "chef", "marketplace": "chef", "path": str(root), "version": version, "enabled": True}
        row.update(extra)
        return row

    def check():
        report = doctor.Report()
        doctor.check_grok(report)
        return report

    def levels(report, area):
        return [row["level"] for row in report.rows if row["area"] == area]

    cases = []

    state.update(listed=[plugin(installed)], inspection=inspection(installed), list_code=0)
    cases.append(("separate-install", check(), {"grok-agents": ["OK"], "grok-native": ["OK"], "version": ["OK"]}))

    outside = inspection(installed)
    outside["agents"][0]["source"]["path"] = str(other / "grok" / "agents" / "researcher.md")
    state.update(listed=[plugin(installed)], inspection=outside)
    cases.append(("agent-outside-install", check(), {"grok-agents": ["WARN"], "grok-native": ["OK"]}))

    state.update(listed=[{"name": "notes", "marketplace": "notes", "path": str(other)}], inspection=inspection(running_root))
    cases.append(("missing-from-plugin-list", check(), {"grok-agents": ["WARN"], "grok-native": ["WARN"]}))

    state.update(listed=[plugin(installed, version="0.0.0")], inspection=inspection(installed))
    cases.append(("version-differs", check(), {"grok-agents": ["OK"], "grok-native": ["OK"], "version": ["WARN"]}))

    state.update(listed=[plugin(running_root), plugin(installed)], inspection=inspection(running_root))
    cases.append(("duplicate-installs", check(), {"grok-native": ["WARN"]}))

    state.update(listed=[plugin(installed)], inspection=inspection(installed, enabled=False))
    cases.append(("disabled", check(), {"grok-agents": ["OK"], "grok-native": ["WARN"]}))

    state.update(listed=[plugin(installed)], inspection=inspection(other))
    cases.append(("inspect-selects-other-copy", check(), {"grok-agents": ["WARN"], "grok-native": ["WARN"]}))

    state.update(list_code=1, listed=[plugin(running_root)], inspection=inspection(running_root))
    cases.append(("plugin-list-unreadable", check(), {"grok-agents": ["WARN"], "grok-native": ["WARN"]}))
    state["list_code"] = 0

    manifest = installed / ".grok-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"version": running}), encoding="utf-8")
    listed = plugin(installed)
    del listed["version"]
    state.update(listed=[listed], inspection=inspection(installed))
    cases.append(("version-from-install-manifest", check(), {"grok-agents": ["OK"], "grok-native": ["OK"], "version": ["OK"]}))

    kept = inspection(installed, roles=doctor.GROK_NATIVE_ROLES[:-1])
    state.update(listed=[plugin(installed)], inspection=kept)
    cases.append(("missing-role", check(), {"grok-agents": ["WARN"], "grok-native": ["OK"]}))

    doubled = inspection(installed)
    doubled["agents"].append({"name": doubled["agents"][0]["name"], "source": dict(doubled["agents"][0]["source"])})
    state.update(listed=[plugin(installed)], inspection=doubled)
    cases.append(("duplicate-agent-source", check(), {"grok-agents": ["WARN"], "grok-native": ["OK"]}))

    for name, report, expected in cases:
        with scenario("grok_install", name):
            for area, want in expected.items():
                assert levels(report, area) == want
