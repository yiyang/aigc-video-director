"""Local workbench API tests."""

import pytest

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
    resp = client.post(
        f"/api/shots/{shot_id}",
        json={"title": "新标题", "template": "chart_card", "params": {"values": [1, 3]}},
    )
    assert resp.status_code == 200
    state = resp.json()
    assert state["shots"][shot_id]["title"] == "新标题"
    assert client.get("/api/frame?t=100").status_code == 200


def test_generated_source_requires_snapshot(tmp_path):
    client, proj = _client(tmp_path)
    resp = client.post(f"/api/shots/{proj.shots[0].id}", json={"source": "generated"})
    assert resp.status_code == 400


def test_assets_endpoint_lists_registered_materials(tmp_path):
    client, proj = _client(tmp_path)
    resp = client.get("/api/assets")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_patch_shot_accepts_background_layer(tmp_path):
    from avd.domain.scene import Asset

    png = tmp_path / "bg.png"
    png.write_bytes(_png_bytes())
    client, proj = _client(tmp_path)
    proj.assets["a1"] = Asset(
        id="a1",
        path=str(png),
        sha256="0" * 64,
        mime_type="image/png",
        size_bytes=png.stat().st_size,
        source="stock",
    )

    shot_id = proj.shots[0].id
    resp = client.post(
        f"/api/shots/{shot_id}",
        json={"background_asset_id": "a1", "background_scrim": 0.4, "background_opacity": 0.8},
    )
    assert resp.status_code == 200
    shot = resp.json()["shots"][shot_id]
    assert shot["background_asset_id"] == "a1"
    assert shot["background_scrim"] == pytest.approx(0.4)
    assert shot["source"] == "stock"
    assert "<image" in client.get("/api/frame?t=100").text


def test_patch_shot_rejects_unknown_background_asset(tmp_path):
    client, proj = _client(tmp_path)
    resp = client.post(f"/api/shots/{proj.shots[0].id}", json={"background_asset_id": "missing"})
    assert resp.status_code == 400


def _png_bytes() -> bytes:
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        payload = tag + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload))

    raw = b"\x00\xff\x00\x00"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
