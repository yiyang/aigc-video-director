"""Voice-first timeline derivation and vector template tests."""

from avd.config.models import ProjectConfig, TimelineConfig
from avd.domain.scene import Element, NarrationLine, Project
from avd.render.layout import layout_text, measure_text, wrap_text
from avd.timeline.builder import build_timeline, derive_shot_bounds
from avd.timeline.script import parse_script
from avd.timeline.templates import render_shot_elements


SCRIPT = "第一句讲清楚概念。\n第二句展开论证，把机制说透。\n第三句收束并给出结论。"


def test_parse_script_creates_aligned_shots():
    lines, shots = parse_script(SCRIPT)
    assert len(lines) == 3
    assert len(shots) == 3
    assert shots[0].narration_ids == [lines[0].id]
    assert lines[1].start_ms >= lines[0].end_ms


def test_voice_first_bounds_follow_narration_timings():
    lines, shots = parse_script(SCRIPT)
    lines[0].start_ms, lines[0].end_ms = 0, 1200
    lines[1].start_ms, lines[1].end_ms = 1500, 5200
    lines[2].start_ms, lines[2].end_ms = 5500, 6400
    bounds = derive_shot_bounds(shots, lines, TimelineConfig(shot_padding_ms=100, min_shot_ms=500))
    assert bounds[0][1] == 0
    assert bounds[1][1] >= 1200
    assert bounds[2][2] >= 900
    assert sum(b[2] for b in bounds) >= 6400


def test_build_timeline_is_idempotent_and_hash_stable():
    lines, shots = parse_script(SCRIPT)
    cfg = ProjectConfig()
    proj = Project(id="p", name="p", narrations=lines, shots=shots)
    build_timeline(proj, cfg)
    hashes = [c.content_hash for c in proj.tracks[0].clips]
    build_timeline(proj, cfg)
    assert [c.content_hash for c in proj.tracks[0].clips] == hashes
    assert all(c.source == "vector" for c in proj.tracks[0].clips)


def test_templates_produce_valid_elements():
    lines, shots = parse_script(SCRIPT)
    shot = shots[0]
    shot.template = "chart_card"
    shot.params = {"values": [1.2, 4.5, 3.1], "labels": ["A", "B", "C"]}
    elements = render_shot_elements(shot, [lines[0]], 1080, 1920, Project().style)
    assert any(e.kind == "chart" for e in elements)
    assert all(isinstance(e, Element) for e in elements)


def test_cjk_wrapping_and_overflow_detection():
    tokens = Project().style
    long_text = "量子力学路径积分的相位叠加机制" * 8
    result = layout_text(long_text, 600, 200, tokens, font_token="body")
    assert len(result.lines) > 1
    assert all(measure_text(line, result.font_size) <= 600 + 2 for line in result.lines)
    tight = layout_text(long_text, 600, 20, tokens, font_token="body")
    assert tight.overflow is True
    assert wrap_text("hello world", 40, 20)
