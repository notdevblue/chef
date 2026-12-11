import json
from types import SimpleNamespace

from chef.cli import onboard
from chef.infrastructure import user_config

def test_headless_grok_uses_the_effective_hook_inventory(tmp_path, monkeypatch):
    root = tmp_path / "plugin"
    package = {"name": "chef", "path": str(root), "enabled": True, "trusted": True}
    hook = {"source": {"type": "plugin", "plugin_name": "chef"}, "target": str(root / "hooks/hooks.json")}
    inventory = {"plugins": [package], "projectTrusted": False, "hooks": [hook]}
    monkeypatch.setattr(onboard, "PLUGIN_ROOT", root)
    monkeypatch.setattr(onboard.shutil, "which", lambda *args, **kwargs: "grok")
    monkeypatch.setattr(onboard.native_inventory, "native_json", lambda *args, **kwargs: inventory)
    monkeypatch.setattr(onboard, "read_host_json", lambda *args: [{**package, "marketplace": "chef"}])
    assert onboard.host_checks("grok", str(tmp_path), "", False, local=False) == str(root)
