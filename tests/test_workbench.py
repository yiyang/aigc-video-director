"""Local workbench API tests."""

from avd.config.models import ProjectConfig
from avd.domain.scene import Project
from avd.timeline.builder import build_timeline
from avd.timeline.script import parse_script
from avd.web.app import create_app


def _client(tmp_path):
    from fastapi.testclient import TestClient

    cfg = ProjectConfig()
    lines, shots = parse_script("一句概念。\n两句论证。")
    proj = Project(id="wb", name="wb", narrations=lines, shots=shots)
    build_timeline(proj, cfg)
    return TestClient(create_app(tmp_path, cfg, proj)), proj


def test_state_and_frame(tmp_path):
    client, proj = _client(tmp_path)
    state = client.get("/api/state").json()
    assert state["project_id"] == "wb"
    assert len(state["clips"]) == 2
    resp = client.get("/api/frame?t=500")
    assert resp.status_code == 200
    assert "<svg" in resp.text


def test_patch_shot_rebuilds_timeline(tmp_path):
    client, proj = _client(tmp_path)
    shot_id = proj.shots[0].id
    resp = client.post(f"/api/shots/{shot_id}", json={"title": "新标题", "template": "chart_card", "params": {"values": [1, 3]}})
    assert resp.status_code == 200
    state = resp.json()
    assert state["shots"][shot_id]["title"] == "新标题"
    assert client.get("/api/frame?t=100").status_code == 200


def test_generated_source_requires_snapshot(tmp_path):
    client, proj = _client(tmp_path)
    resp = client.post(f"/api/shots/{proj.shots[0].id}", json={"source": "generated"})
    assert resp.status_code == 400
