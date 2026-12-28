"""Tests for mixed-source shots, layer ordering and the style presets."""

from __future__ import annotations

from pathlib import Path

import pytest

from avd.config.models import ProjectConfig
from avd.domain.scene import Asset, Clip, Element, NarrationLine, Project, Shot, Track
from avd.render.svg import render_frame_svg
from avd.style.presets import STYLES, get_style, style_palette
from avd.timeline.builder import build_timeline


def _png_bytes() -> bytes:
    """A tiny valid PNG (1x1, solid colour) built without extra dependencies."""
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        payload = tag + data
        return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload))

    raw = b"\x00\xff\x00\x00"  # filter byte + one RGB pixel
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _project_with_asset(tmp_path: Path) -> tuple[Project, str]:
    png = tmp_path / "bg.png"
    png.write_bytes(_png_bytes())
    asset = Asset(
        id="a1",
        path=str(png),
        sha256="0" * 64,
        mime_type="image/png",
        size_bytes=png.stat().st_size,
        source="stock",
    )
    line = NarrationLine(id="n1", text="测试一句。", start_ms=0, end_ms=1000)
    shot = Shot(
        id="s1",
        title="测试",
        narration_ids=["n1"],
        source="vector",
        template="narration_card",
        order=0,
    )
    project = Project(id="p", name="p", width=1080, height=1920, fps=30)
    project.narrations = [line]
    project.shots = [shot]
    project.assets = {"a1": asset}
    return project, shot.id


def test_background_asset_produces_image_layer_behind_vector(tmp_path: Path) -> None:
    project, shot_id = _project_with_asset(tmp_path)
    shot = project.shots[0]
    shot.background_asset_id = "a1"
    shot.background_scrim = 0.3

    build_timeline(project, ProjectConfig())
    clip = next(c for c in project.tracks[0].clips if c.shot_id == shot_id)
    kinds = [(e.id, e.kind, e.z) for e in clip.elements]

    assert any(k == "image" for _, k, _ in kinds)
    # The background must sit behind the vector layer.
    image_z = next(z for _, k, z in kinds if k == "image")
    text_z = next(z for _, k, z in kinds if k == "text")
    assert image_z < text_z


def test_scrim_layer_is_added_when_requested(tmp_path: Path) -> None:
    project, shot_id = _project_with_asset(tmp_path)
    project.shots[0].background_asset_id = "a1"
    project.shots[0].background_scrim = 0.5

    build_timeline(project, ProjectConfig())
    clip = next(c for c in project.tracks[0].clips if c.shot_id == shot_id)
    scrims = [e for e in clip.elements if e.id.endswith("-bg-scrim")]
    assert len(scrims) == 1
    assert scrims[0].opacity == pytest.approx(0.5)


def test_no_scrim_layer_when_scrim_is_zero(tmp_path: Path) -> None:
    project, shot_id = _project_with_asset(tmp_path)
    project.shots[0].background_asset_id = "a1"
    project.shots[0].background_scrim = 0.0

    build_timeline(project, ProjectConfig())
    clip = next(c for c in project.tracks[0].clips if c.shot_id == shot_id)
    assert not [e for e in clip.elements if e.id.endswith("-bg-scrim")]


def test_image_is_inlined_as_data_uri(tmp_path: Path) -> None:
    """cairosvg cannot resolve local paths in <image href>; frames must be self-contained."""
    project, shot_id = _project_with_asset(tmp_path)
    project.shots[0].background_asset_id = "a1"

    build_timeline(project, ProjectConfig())
    svg = render_frame_svg(project, 100)
    assert "<image" in svg
    assert "data:image/png;base64," in svg
    assert str(tmp_path) not in svg


def test_elements_are_painted_in_z_order(tmp_path: Path) -> None:
    project = Project(id="p", name="p", width=400, height=400, fps=30)
    project.tracks.append(Track(id="visual", kind="visual"))
    clip = Clip(
        id="c1",
        start_ms=0,
        duration_ms=1000,
        elements=[
            Element(id="z-late", kind="rect", z=10),
            Element(id="z-early", kind="rect", z=-10),
        ],
    )
    project.tracks[0].clips.append(clip)
    svg = render_frame_svg(project, 100)
    assert svg.index("z-early") < svg.index("z-late")


def test_style_palette_maps_onto_semantic_tokens() -> None:
    for key in STYLES:
        palette = style_palette(get_style(key))
        assert set(palette) == {"bg", "surface", "fg", "muted", "accent", "danger", "success", "warn"}
        for name, value in palette.items():
            assert value.startswith("#"), f"{key}.{name} 不是合法颜色"


def test_knowledge_styles_exist_for_chinese_content() -> None:
    knowledge = [k for k, s in STYLES.items() if "知识" in s.tags]
    assert knowledge, "缺少面向中文知识内容的风格"
    for key in knowledge:
        assert get_style(key).text_bearing is True


def test_v5_styles_are_preserved() -> None:
    """Styles ported from the v5 branch must stay available."""
    for key in ("cinematic", "shonen", "scifi", "watercolor", "studio_portrait"):
        assert key in STYLES
