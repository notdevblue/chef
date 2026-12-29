"""Read-only dashboard: path escape, structured pending, and answer rejection."""
import json
import os
import threading
import urllib.error
import urllib.request
from urllib.parse import quote

import pytest
from chef.dashboard import server as dashboard
from chef.slots import commands as slots

from tests.integration.mission.test_question_record import publish

def directory_alias(link, target):
    if os.name == "nt":
        import _winapi
        return _winapi.CreateJunction(str(target), str(link))
    link.symlink_to(target, target_is_directory=True)

class World:
    def __init__(self, tmp_path):
        self.main = tmp_path / "main"
        self.slot_root = tmp_path / "slot_root"
        adapter_dir = self.main / ".claude" / "orchestrator"
        adapter_dir.mkdir(parents=True)
        adapter = {"schema": 1, "project": "FAKE", "paths": {"vcsRoot": ".", "stateDir": "_My/missions"},
                   "slots": {"enabled": True, "names": ["slot1", "slot2"], "client": "fake_{name}", "prepare": []}}
        (adapter_dir / "adapter.json").write_text(json.dumps(adapter), encoding="utf-8")
        (adapter_dir / "local.json").write_text(json.dumps({"slots": {"root": str(self.slot_root).replace("\\", "/")}}), encoding="utf-8")
        self.outside = tmp_path / "outside"
        self.outside.mkdir()
        (self.outside / "secret.md").write_text("비밀", encoding="utf-8")

    @property
    def config(self):
        located = slots.locate(str(self.main))
        return slots.Config(located, slots.read_adapter(located.adapter_path))

    def mission(self, slot, mission_id, files=None):
        base = self.main if slot == "main" else self.slot_root / slot
        folder = base / "_My" / "missions" / mission_id
        folder.mkdir(parents=True)
        (folder / "mission.md").write_text(f"# 미션 {mission_id}\n\n상태: 진행\n현재 단계: impl\n확인 A: 승인\n\n## 목표\n\n목표\n", encoding="utf-8")
        for name, text in (files or {}).items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return folder

    def get(self, target):
        status, _, body = dashboard.route(self.config, target)
        return status, body.decode("utf-8", errors="replace")

@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("HAN_ADAPTERS_DIR", str(tmp_path / "no-registry"))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    return World(tmp_path)

def test_view_refuses_paths_outside_allowed_roots(world):
    inside = world.mission("slot1", "run-1")
    assert world.get("/view?path=" + quote(str(inside / "mission.md"), safe=""))[0] == 200
    assert world.get("/view?path=" + quote(str(world.outside / "secret.md"), safe=""))[0] == 403
    assert world.get("/view?path=" + quote("relative/mission.md", safe=""))[0] == 403

def test_loopback_serves_reads_and_rejects_answer_posts(world):
    world.mission("slot1", "run-1")
    server = dashboard.Server(world.config, 0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        host, port = server.server_address
        assert host == "127.0.0.1"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            assert response.status == 200
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/view?path=x", timeout=5)
        assert caught.value.code == 403
        caught.value.close()
        request = urllib.request.Request(f"http://127.0.0.1:{port}/answer", data=b"{}", method="POST")
        with pytest.raises(urllib.error.HTTPError) as posted:
            urllib.request.urlopen(request, timeout=5)
        assert posted.value.code == 501
        posted.value.close()
        with pytest.raises(OSError):
            dashboard.Server(world.config, port)
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
    dashboard.Server(world.config, port).server_close()

def test_private_alias_is_not_served(world):
    withdrawn = world.mission("main", "withdrawn")
    publish(withdrawn, "confirm-A.md", "확인 A", [("범위", "withdrawn"), ("일정", "pending")], answer="철회")
    found = next(item for location in dashboard.collect(world.config) for item in location.missions if item.id == "withdrawn")
    summary = found.questions["confirm-A.md"]
    assert summary.pending and summary.pending_count == 1
    assert sum(item.status == "withdrawn" for item in summary.items) == 1
    assert "confirm-A.md" in found.questions and "confirm-A.md" not in found.question_issues
    page = world.get("/mission?slot=main&id=withdrawn")[1]
    assert "범위" in page and "일정" in page
    folder = world.mission("slot1", "aliases")
    directory_alias(folder / "ask-escape.md", world.outside)
    status, _ = world.get("/view?path=" + quote(str(folder / "ask-escape.md" / "secret.md"), safe=""))
    assert status == 403
    publish(folder, "ask-1.md", "질문", [("결정", "pending")])
    publish(folder, "ask-scope.md", "범위", [("결정", "pending")])
    (folder / "details").mkdir(exist_ok=True)
    (folder / "details" / "ask-1.md").write_text("# 상세\n", encoding="utf-8")
    escaped = world.slot_root / "slot1" / "_My" / "missions" / "escaped"
    directory_alias(escaped, world.outside)
    (world.outside / "mission.md").write_text("# 밖\n\n상태: 진행\n현재 단계: impl\n\n## 목표\n\n밖\n", encoding="utf-8")
    page = world.get("/")[1]
    assert "ask-1.md" in page and "ask-scope.md" in page
    collected = {item.id for location in dashboard.collect(world.config) for item in location.missions}
    assert "aliases" in collected and "escaped" not in collected
    assert "details/ask-1.md" in world.get("/mission?slot=slot1&id=aliases")[1]
    rows = world.main / "_My" / "missions" / "slots.tsv"
    rows.parent.mkdir(parents=True, exist_ok=True)
    rows.write_text(
        "name\tpath\tclient\tcreated\tsynced\tstate\n"
        f"slot1\t{(world.slot_root / 'slot1').as_posix()}\tfake_slot1\t-\t-\tready\n"
        f"slot2\t{world.outside.as_posix()}\tfake_slot2\t-\t-\tready\n", encoding="utf-8")
    labels = {location.label for location in dashboard.collect(world.config)}
    assert "slot1" in labels and "slot2" not in labels
    publish(world.mission("main", "run-1"), "ask-1.md", "질문", [("결정", "pending")])
    card = world.get("/")[1].split('data-slot="main"')[1].split("</article>")[0]
    assert card.index('<section class="ask"><h3>내 결정') < card.index("<h3>목표")
    assert ">main</span>" in card and ">메인</span>" not in card
    detail = world.get("/mission?slot=main&id=run-1")[1]
    assert detail.index('class="work-section ask"><h2>내 결정') < detail.index("<h2>목표")
    closed = world.mission("slot1", "closed-1")
    header = "id\tgoal\tfiles\tdone\tverify\ttimebox\tforbid\thuman\tafter\tunit\tstarted\tstatus\n"
    (closed / "mission.md").write_text("# 닫힌 미션\n\n상태: 닫힘\n현재 단계: impl\n\n## 목표\n\n목표\n", encoding="utf-8")
    (closed / "units.tsv").write_text(header + "u1\tgoal\t-\tdone\t-\t-\t-\t-\t-\t-\t-\tdone\n", encoding="utf-8")
    (closed / "ask-closed.md").write_text("# 닫힌 질문\n", encoding="utf-8")
    for path, stamp in ((closed / "mission.md", 1_700_000_000), (closed / "units.tsv", 1_700_000_100), (closed / "ask-closed.md", 1_700_000_200)):
        os.utime(path, (stamp, stamp))
    found = next(item for location in dashboard.collect(world.config, overview=True) for item in location.missions if item.id == "closed-1")
    overview = world.get("/")[1]
    (world.slot_root / "slot1/_My/missions/aliases/units.tsv").write_text(header + "u1\t남은 일\t-\t아직\t-\t-\t-\t-\t-\t-\t-\ttodo\n", encoding="utf-8")
    running = world.get("/")[1]
    assert found.state_updated == 1_700_000_100 and "닫힌 미션" in overview and "remaining-more" not in overview + running
    assert "남은 1개" in running and "남은 작업" in world.get("/mission?slot=slot1&id=aliases")[1]
