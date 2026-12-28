"""时间轴与 SRT 测试。"""

import pytest

from aigc_director.domain.errors import PlanningError
from aigc_director.script.composer import StoryboardComposer
from aigc_director.timeline.planner import plan_duration
from aigc_director.timeline.timeline import (
    build_timeline,
    format_srt_time,
    positions_for_style,
    render_srt,
)


def test_format_srt_time():
    assert format_srt_time(0) == "00:00:00,000"
    assert format_srt_time(3661123) == "01:01:01,123"
    with pytest.raises(ValueError):
        format_srt_time(-1)


def test_build_timeline_and_srt(story):
    plan = plan_duration(target_total_sec=20, max_segments=5)
    board = StoryboardComposer().compose(story, plan)
    tl = build_timeline(board, plan, target_duration_sec=20, tolerance_sec=2)
    assert len(tl.entries) == len(board.shots)
    assert tl.total_sec == board.total_duration_sec
    assert tl.in_tolerance
    srt = render_srt(tl)
    assert "00:00:00,000 -->" in srt
    assert str(len(tl.entries)) in srt


def test_build_timeline_rejects_mismatched_plan(story):
    board = StoryboardComposer().compose(story)
    plan = plan_duration(target_total_sec=20, max_segments=3)
    with pytest.raises(PlanningError, match="不一致"):
        build_timeline(board, plan)


def test_positions_for_style():
    assert len(positions_for_style("pyramid", 3)) == 3
    assert len(positions_for_style("focus", 5)) == 5
    assert all(0 <= x <= 1 and 0 <= y <= 1 for x, y in positions_for_style("split", 4))
