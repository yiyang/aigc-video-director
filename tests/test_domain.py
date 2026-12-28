"""领域模型不变量测试。"""

import pytest
from pydantic import ValidationError

from aigc_director.domain.enums import AspectRatio, JobStatus, RhythmStyle, ShotKind
from aigc_director.domain.models import JobRecord, Shot, StoryInput, Storyboard, Timeline, TimelineEntry


def test_story_input_sanitizes_output_name():
    s = StoryInput(theme="测试", summary="梗概", output_name="my series/01!")
    assert s.output_name == "my_series_01_"
    assert s.script_prompt == "测试。梗概"


def test_story_input_rejects_blank():
    with pytest.raises(ValidationError):
        StoryInput(theme="", summary="x")


def test_shot_auto_adds_no_text():
    shot = Shot(number=1, title="开场", golden_hook="钩子", visual_prompt="雨夜街道")
    assert "无文字" in shot.visual_prompt


def test_storyboard_requires_contiguous_numbers():
    shot = Shot(number=2, title="开场", golden_hook="钩子", visual_prompt="雨夜，无文字")
    with pytest.raises(ValidationError, match="连续"):
        Storyboard(
            project_id="p", overall_title="t", plot_twist="tw", style_key="dark",
            rhythm_style=RhythmStyle.MANJU, aspect_ratio=AspectRatio.VERTICAL, shots=[shot],
        )


def test_timeline_continuity_and_at():
    e1 = TimelineEntry(shot_number=1, start_ms=0, end_ms=4000, duration_ms=4000)
    e2 = TimelineEntry(shot_number=2, start_ms=4000, end_ms=9000, duration_ms=5000)
    tl = Timeline(entries=[e1, e2], target_duration_sec=9, tolerance_sec=1)
    assert tl.total_ms == 9000
    assert tl.in_tolerance
    assert tl.at(3999).shot_number == 1
    assert tl.at(4000).shot_number == 2
    with pytest.raises(ValueError):
        tl.at(9000)


def test_timeline_rejects_gap():
    e1 = TimelineEntry(shot_number=1, start_ms=0, end_ms=4000, duration_ms=4000)
    e2 = TimelineEntry(shot_number=2, start_ms=5000, end_ms=9000, duration_ms=4000)
    with pytest.raises(ValidationError, match="空洞"):
        Timeline(entries=[e1, e2])


def test_job_state_machine():
    job = JobRecord(job_id="j1", input=StoryInput(theme="t", summary="s"))
    job.transition(JobStatus.PLANNED, note="ok")
    assert job.status is JobStatus.PLANNED
    with pytest.raises(ValueError, match="非法状态迁移"):
        job.transition(JobStatus.RENDERING)
