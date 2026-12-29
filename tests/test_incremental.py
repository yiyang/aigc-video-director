"""Incremental rendering, asset library and end-to-end sample tests."""

import json

import pytest

from avd.config.models import ProjectConfig
from avd.domain.dsl import load_project
from avd.orchestration.engine import RenderEngine
from avd.storage.assets import AssetLibrary, hash_file
from avd.storage.db import Database
from avd.timeline.builder import build_timeline
from avd.timeline.script import parse_script


def test_asset_dedup_and_snapshot(tmp_path):
    db = Database(tmp_path / "avd.sqlite3")
    lib = AssetLibrary(db, tmp_path / "assets")
    src = tmp_path / "clip.png"
    src.write_bytes(b"fake-png-content")
    a1 = lib.register(src, source="stock")
    a2 = lib.register(src, source="stock")
    assert a1.id == a2.id and a1.sha256 == hash_file(src)
    snap = lib.adopt_snapshot("s1", src, prompt="a scene", model="test-model")
    assert snap.source == "generated" and snap.snapshot_of == "s1"
    assert snap.id != a1.id


@pytest.mark.integration
@pytest.mark.requires_ffmpeg
def test_end_to_end_incremental_render(tmp_path):
    cfg = ProjectConfig.from_json(json.dumps({
        "name": "sample",
        "render": {"width": 160, "height": 284, "fps": 6},
        "audio": {"tts_backend": "silent"},
        "compose": {"audio_codec": "none", "video_codec": "libx264", "preset": "ultrafast", "crf": 30},
    }))
    lines, shots = parse_script("第一句概念。\n第二句展开。\n第三句收束。")
    from avd.domain.scene import Project

    proj = Project(id="sample", name="sample", width=160, height=284, fps=6, narrations=lines, shots=shots)
    build_timeline(proj, cfg)
    root = tmp_path / "proj"
    root.mkdir()

    r1 = RenderEngine(proj, cfg, root).run()
    assert r1.output_mp4.exists()
    assert r1.srt_path.exists()
    assert (r1.bundle_dir / "project.json").exists()
    assert len(r1.dirty_clips) == 3 and not r1.cached_clips
    assert r1.qc and r1.qc.ok

    # Re-run unchanged: everything cached.
    r2 = RenderEngine(proj, cfg, root).run()
    assert r2.dirty_clips == [] and len(r2.cached_clips) == 3

    # Modify one shot: only that clip becomes dirty.
    proj.shots[1].params["font_size"] = 44
    build_timeline(proj, cfg)
    r3 = RenderEngine(proj, cfg, root).run()
    assert len(r3.dirty_clips) == 1 and len(r3.cached_clips) == 2
    reloaded = load_project(root / "output" / "bundle" / "project.json")
    assert reloaded.id == "sample"
