"""A configured registry path that is missing still fails closed."""
from chef.cli import doctor
from chef.infrastructure import user_config
from chef.workers import releases

from tests.support import isolate


def test_missing_registry_fails(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "home/.chef/config.json")
    report = doctor.run("codex")
    assert any(row["level"] == "FAIL" and row["area"] == "registry" for row in report.rows)

def test_doctor_flags_disagreeing_enabled_chef_installs(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "home/.chef/config.json")
    versions = {"claude": "1.2.3", "grok": "1.2.4"}

    def install(runtime, cwd, env):
        if runtime not in versions:
            raise ValueError("absent")
        return {"root": str(tmp_path), "version": versions[runtime]}

    monkeypatch.setattr(releases, "install_of", install)
    report = doctor.run("codex")
    flagged = [row for row in report.rows if row["area"] == "install-versions"]
    assert len(flagged) == 1 and flagged[0]["level"] == "WARN"
    assert versions["claude"] in flagged[0]["text"] and versions["grok"] in flagged[0]["text"]
    matched = doctor.Report()
    monkeypatch.setattr(releases, "install_of", lambda runtime, cwd, env: {"root": str(tmp_path), "version": "1.2.3"})
    releases.note_install_skew(matched)
    assert not any(row["area"] == "install-versions" for row in matched.rows)
