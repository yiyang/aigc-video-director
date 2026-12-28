"""Scene DSL structural and semantic validation tests."""

import pytest

from avd.domain.dsl import DSLValidationError, clip_hash, project_hash, validate_project
from avd.domain.scene import Asset, Clip, Element, NarrationLine, Project, Shot, Track


def _base_project() -> Project:
    return Project(
        id="p1",
        name="test",
        narrations=[NarrationLine(id="n1", text="第一句", start_ms=0, end_ms=1500)],
        shots=[Shot(id="s1", title="镜头一", narration_ids=["n1"], source="vector")],
        tracks=[
            Track(
                id="visual",
                kind="visual",
                clips=[Clip(id="c1", shot_id="s1", start_ms=0, duration_ms=1500, narration_ids=["n1"])],
            )
        ],
    )


def test_valid_project_hash_is_stable():
    p = _base_project()
    validate_project(p)
    h1 = project_hash(p)
    h2 = project_hash(p)
    assert h1 == h2 and len(h1) == 64
    assert clip_hash(p, "c1") == clip_hash(p, "c1")


def test_dangling_narration_rejected():
    p = _base_project()
    p.shots[0].narration_ids.append("n_missing")
    with pytest.raises(DSLValidationError, match="不存在的旁白"):
        validate_project(p)


def test_generated_shot_requires_snapshot():
    p = _base_project()
    p.shots[0].source = "generated"
    with pytest.raises(DSLValidationError, match="尚未采纳快照"):
        validate_project(p)
    p.assets["snap_s1"] = Asset(
        id="snap_s1", path="/tmp/a.png", sha256="a" * 64, source="generated", snapshot_of="s1"
    )
    p.shots[0].snapshot_id = "snap_s1"
    validate_project(p)


def test_overlapping_clips_rejected():
    with pytest.raises(ValueError, match="重叠"):
        Track(
            id="visual",
            kind="visual",
            clips=[
                Clip(id="c1", start_ms=0, duration_ms=1500),
                Clip(id="c2", start_ms=1000, duration_ms=1000),
            ],
        )


def test_duplicate_element_ids_rejected():
    p = _base_project()
    p.tracks[0].clips[0].elements = [
        Element(id="e1", kind="text", text="a"),
        Element(id="e1", kind="text", text="b"),
    ]
    with pytest.raises(DSLValidationError, match="元素 id 重复"):
        validate_project(p)
