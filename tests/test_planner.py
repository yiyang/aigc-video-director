"""时长规划器：完整迁移旧版 7 条规则断言，并覆盖泛化 DP。"""

import pytest

from aigc_director.domain.errors import PlanningError
from aigc_director.timeline.planner import plan_duration, plan_segment_durations


def test_default_is_about_30s():
    n, durations, total = plan_segment_durations()
    assert n == len(durations)
    assert all(d in (4, 5) for d in durations)
    assert total == sum(durations)
    assert 28 <= total <= 32
    assert n <= 10


def test_five_second_shots_not_bunched():
    n, durations, total = plan_segment_durations(target_total_sec=30)
    k = durations.count(5)
    if k > 1:
        assert any(d == 4 for d in durations[:k])
    assert durations != []


def test_more_cuts_more_segments():
    n_more, _, total_more = plan_segment_durations(prefer_more_cuts=True)
    n_less, _, total_less = plan_segment_durations(prefer_more_cuts=False)
    assert n_more >= n_less
    assert abs(total_more - 30) <= 2 and abs(total_less - 30) <= 2


def test_max_segments_respected():
    n, durations, total = plan_segment_durations(target_total_sec=30, max_segments=5)
    assert n <= 5
    assert total == sum(durations)
    assert total <= 30


def test_target_duration_scales():
    for target in (20, 50):
        n, durations, total = plan_segment_durations(target_total_sec=target)
        assert total == sum(durations)
        assert abs(total - target) <= 2


def test_invalid_segment_duration_rejected():
    with pytest.raises(ValueError):
        plan_segment_durations(allowed_durations=[3])


def test_tiny_target_falls_back_to_single_segment():
    n, durations, total = plan_segment_durations(target_total_sec=4)
    assert (n, durations, total) == (1, [4], 4)


def test_generalized_dp_allows_three_options():
    plan = plan_duration(target_total_sec=30, allowed_durations=(4, 5, 6), max_segments=7)
    assert all(d in (4, 5, 6) for d in plan.durations)
    assert plan.planned_total == sum(plan.durations)
    assert abs(plan.planned_total - 30) <= 2


def test_unreachable_target_returns_closest():
    plan = plan_duration(target_total_sec=7, allowed_durations=(4, 5), tolerance_sec=0, max_segments=3)
    assert not plan.in_tolerance
    assert plan.planned_total in (8, 9)
    assert abs(plan.planned_total - 7) == 1


@pytest.mark.parametrize("kwargs", [
    {"allowed_durations": ()},
    {"allowed_durations": (2, 4), "min_duration_sec": 4},
    {"target_total_sec": 0},
    {"max_segments": 0},
])
def test_invalid_parameters(kwargs):
    with pytest.raises(PlanningError):
        plan_duration(**kwargs)
