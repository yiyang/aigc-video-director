"""确定性时长规划器（升级版）。

保留旧接口 `plan_segment_durations`，并泛化为任意单镜时长集合上的精确 DP：
在 [target - tolerance, target + tolerance] 内寻找最优镜头数与时长的组合；
若约束使目标不可达，则给出最接近目标的确定性解，且绝不静默生成非法单镜时长。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from aigc_director.domain.errors import PlanningError


@dataclass(frozen=True)
class DurationPlan:
    segment_count: int
    durations: tuple[int, ...]
    planned_total: int
    target_total: int
    tolerance: int
    in_tolerance: bool
    prefer_more_cuts: bool


def _reachable_combinations(n: int, allowed: tuple[int, ...], limit: int) -> dict[int, tuple[int, ...]]:
    """DP：n 个镜头在总时长上限 limit 内的可达总和与一种代表组合。"""
    states: dict[int, tuple[int, ...]] = {0: ()}
    for _ in range(n):
        nxt: dict[int, tuple[int, ...]] = {}
        for total, combo in states.items():
            for d in allowed:
                candidate = total + d
                if candidate <= limit and candidate not in nxt:
                    nxt[candidate] = combo + (d,)
        states = nxt
        if not states:
            break
    return states


def _spread_long_shots(durations: Sequence[int], shortest: int) -> tuple[int, ...]:
    """把长镜头均匀散开，避免堆在片头，同时保持总数不变。"""
    n = len(durations)
    long_indices = [i for i, d in enumerate(durations) if d > shortest]
    k = len(long_indices)
    if k <= 1:
        return tuple(durations)

    # 等距分布长镜位置；若前 k 个全是长镜，则把最后一个后移到中后段
    positions = sorted({min(n - 1, int(round(i * (n - 1) / k))) for i in range(k)})
    attempts = 0
    while len(positions) < k and attempts < 100:
        attempts += 1
        for i in range(n):
            if i not in positions:
                positions.append(i)
                break
    positions = sorted(positions[:k])

    if all(p < k for p in positions) and n > k:
        positions[-1] = min(n - 1, max(k, n // 2))

    result = [shortest] * n
    for p in positions:
        result[p] = max(durations)
    return tuple(result)


def plan_duration(
    target_total_sec: int = 30,
    tolerance_sec: int = 2,
    allowed_durations: Sequence[int] = (4, 5),
    min_duration_sec: int = 4,
    max_segments: int = 10,
    prefer_more_cuts: bool = True,
) -> DurationPlan:
    """精确规划镜头数与逐镜时长。"""
    if target_total_sec < 1 or tolerance_sec < 0 or max_segments < 1:
        raise PlanningError("target_total_sec>=1, tolerance_sec>=0, max_segments>=1 必须成立")
    allowed = tuple(sorted({int(x) for x in allowed_durations}))
    if not allowed:
        raise PlanningError("allowed_durations 不能为空")
    if any(d < min_duration_sec for d in allowed) or min_duration_sec < 1:
        raise PlanningError(f"单镜时长必须 >= min_duration_sec={min_duration_sec}")

    lo = max(0, target_total_sec - tolerance_sec)
    hi = target_total_sec + tolerance_sec
    limit = max(hi, max_segments * min(allowed)) + max(allowed)
    shortest = min(allowed)

    candidates: list[tuple[int, int, int, int, int, tuple[int, ...]]] = []
    for n in range(1, max_segments + 1):
        states = _reachable_combinations(n, allowed, limit)
        if not states:
            continue
        for total, combo in states.items():
            if total < lo:
                continue
            in_band = lo <= total <= hi
            dist = abs(total - target_total_sec)
            spread = _spread_long_shots(combo, shortest)
            # 长镜聚集惩罚：连续长镜越多越差
            longest_run = run = 0
            for d in spread:
                run = run + 1 if d > shortest else 0
                longest_run = max(longest_run, run)
            candidates.append((
                0 if in_band else 1,
                dist,
                longest_run,
                -n if prefer_more_cuts else n,
                n,
                spread,
            ))

    if not candidates:
        # 目标过小或过大，退化为单镜最短/最大镜头数下的最优组合
        for n in range(1, max_segments + 1):
            states = _reachable_combinations(n, allowed, limit)
            for total, combo in states.items():
                candidates.append((
                    1,
                    abs(total - target_total_sec),
                    0,
                    -n if prefer_more_cuts else n,
                    n,
                    _spread_long_shots(combo, shortest),
                ))

    if not candidates:
        raise PlanningError("无法在给定约束下规划任何镜头")

    candidates.sort(key=lambda c: c[:5])
    _, _, _, _, n, durations = candidates[0]
    return DurationPlan(
        segment_count=n,
        durations=durations,
        planned_total=sum(durations),
        target_total=target_total_sec,
        tolerance=tolerance_sec,
        in_tolerance=abs(sum(durations) - target_total_sec) <= tolerance_sec,
        prefer_more_cuts=prefer_more_cuts,
    )


def plan_segment_durations(
    target_total_sec: int | None = None,
    tolerance_sec: int | None = None,
    allowed_durations: Sequence[int] | None = None,
    min_duration_sec: int | None = None,
    max_segments: int | None = None,
    prefer_more_cuts: bool = True,
) -> tuple[int, list[int], int]:
    """兼容旧版签名：返回 (segment_count, durations, planned_total)。

    旧版对非 [4,5] 组合抛 ValueError；新版在 min_duration_sec >= 4 时支持任意组合，
    但仍保留对低于 4 秒镜头的显式拒绝，避免静默产出超预期时长。
    """
    target = int(target_total_sec if target_total_sec is not None else 30)
    tol = int(tolerance_sec if tolerance_sec is not None else 2)
    minimum = int(min_duration_sec if min_duration_sec is not None else 4)
    maximum = int(max_segments if max_segments is not None else 10)
    allowed = list(allowed_durations) if allowed_durations is not None else [4, 5]
    if minimum < 4:
        raise ValueError(f"单镜时长不得低于 4 秒: min_duration_sec={minimum}")
    if any(d < minimum for d in allowed):
        raise ValueError(f"allowed_durations 中的镜头不得低于 {minimum} 秒: {allowed}")
    try:
        plan = plan_duration(
            target_total_sec=target,
            tolerance_sec=tol,
            allowed_durations=allowed,
            min_duration_sec=minimum,
            max_segments=maximum,
            prefer_more_cuts=prefer_more_cuts,
        )
    except PlanningError as exc:
        raise ValueError(str(exc)) from exc
    return plan.segment_count, list(plan.durations), plan.planned_total
