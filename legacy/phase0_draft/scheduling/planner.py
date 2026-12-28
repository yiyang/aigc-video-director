"""Deterministic duration planner with a general constraint solver.

Guarantees:
  - pure function, no wall-clock / randomness / external I/O
  - exact millisecond arithmetic
  - stable tie-breaking so the same inputs always yield the same shot list
  - backwards-compatible ``plan_segment_durations`` entry point
"""

from __future__ import annotations

from collections import Counter
from math import gcd
from functools import reduce

from avd.config.models import SchedulingConfig
from avd.scheduling.models import PacingPoint, ScheduleReport, ShotPlan


def _gcd_of(values: list[int]) -> int:
    return reduce(gcd, values)


def _reachable_totals(n: int, allowed: list[int], max_total: int) -> set[int]:
    """All totals obtainable with exactly n shots from ``allowed``."""
    reachable = {0}
    for _ in range(n):
        reachable = {t + d for t in reachable for d in allowed if t + d <= max_total}
    return reachable


def _spread_allocate(n: int, total: int, allowed: list[int]) -> list[int]:
    """Distribute upgrades evenly across n shots so long shots never bunch up.

    ``allowed`` is sorted ascending. Starts from the minimum duration, computes
    how many upgrade units are available, and assigns them using a cumulative
    Bresenham-style error distribution — deterministic and O(n * len(allowed)).
    """
    base = allowed[0]
    upgrades = [d - base for d in allowed[1:]]
    weights = [0] * n
    budget = total - base * n
    if budget <= 0:
        return [base] * n
    if not upgrades:
        raise ValueError(f"无法凑出总时长 {total}ms：仅有单一允许时长 {base}ms")

    # Maximum number of upgrade steps we can apply evenly.
    step = _gcd_of(upgrades)
    units = budget // step
    unit_value = step

    # Distribute ``units`` as evenly as possible, favoring the center slightly
    # so the opening shot is not always the longest one.
    assigned = [0] * n
    cum_error = 0.0
    ideal = units / n
    for i in range(n):
        cum_error += ideal
        take = int(cum_error)
        cum_error -= take
        assigned[i] = take
    remainder = units - sum(assigned)
    if remainder > 0:
        # Spread extra units from the back to avoid front-loading long shots.
        i = n - 1
        while remainder > 0:
            assigned[i] += 1
            remainder -= 1
            i = (i - 1) % n
    elif remainder < 0:
        i = n - 1
        while remainder < 0 and assigned[i] == 0:
            i -= 1
        assigned[i] -= 1
        remainder += 1

    # Convert integer units into allowed durations, largest upgrades first.
    result = [base] * n
    sorted_up = sorted(upgrades, reverse=True)
    for i in range(n):
        remaining = assigned[i] * unit_value
        for up in sorted_up:
            count = remaining // up
            if count:
                result[i] += count * up
                remaining -= count * up
        if remaining != 0:
            raise ValueError("内部错误：升级分配未收敛")
    if sum(result) != total:
        raise ValueError("内部错误：分配的镜头时长与总时长不一致")
    return result


def _spread_cost(durations: list[int], allowed: list[int]) -> float:
    """Lower is better; penalises long shots clustered at the front or adjacent."""
    if len(durations) < 2:
        return 0.0
    long_threshold = (allowed[0] + allowed[-1]) / 2
    long_positions = [i for i, d in enumerate(durations) if d > long_threshold]
    if len(long_positions) < 2:
        return 0.0
    gaps = [b - a for a, b in zip(long_positions, long_positions[1:])]
    ideal_gap = len(durations) / len(long_positions)
    variance = sum((g - ideal_gap) ** 2 for g in gaps) / len(gaps)
    front_bias = sum(1 for p in long_positions if p < len(long_positions)) * 0.5
    return variance + front_bias


def _build_pacing(shots: list[ShotPlan], beat_interval_ms: int) -> list[PacingPoint]:
    """Classic 4-act tension curve sampled at shot boundaries."""
    n = len(shots)
    if n == 0:
        return []
    points: list[PacingPoint] = []
    for i, shot in enumerate(shots):
        r = i / max(1, n - 1)
        if r < 0.2:
            tension, label = 0.25 + 0.5 * r, "起势"
        elif r < 0.65:
            tension, label = 0.35 + 0.9 * (r - 0.2), "推进"
        elif r < 0.85:
            tension, label = 0.75 + 0.9 * (r - 0.65), "高潮"
        else:
            tension, label = 0.93 - 0.6 * (r - 0.85), "收束"
        points.append(
            PacingPoint(
                at_ms=shot.start_ms,
                tension=round(min(1.0, max(0.0, tension)), 3),
                label=label,
            )
        )
        shot.pacing_weight = round(min(1.0, max(0.0, tension)), 3)
        shot.beat_aligned = beat_interval_ms > 0 and shot.start_ms % beat_interval_ms == 0
    return points


def build_schedule(cfg: SchedulingConfig) -> ScheduleReport:
    """Solve the shot-count and per-shot duration allocation problem."""
    target_ms = round(cfg.target_total_sec * 1000)
    tolerance_ms = round(cfg.tolerance_sec * 1000)
    allowed = sorted({round(d * 1000) for d in cfg.allowed_shot_sec})
    min_shot = round(cfg.min_shot_sec * 1000)
    if not allowed or any(d < min_shot for d in allowed):
        raise ValueError("允许的单镜时长必须非空且不小于 min_shot_sec")

    max_total = max(target_ms + tolerance_ms, cfg.max_shots * allowed[-1]) + allowed[-1]
    lo, hi = max(0, target_ms - tolerance_ms), target_ms + tolerance_ms

    best: tuple | None = None
    for n in range(1, cfg.max_shots + 1):
        totals = _reachable_totals(n, allowed, max_total)
        if not totals:
            continue
        # Consider candidates within tolerance first; if none, the closest ones.
        in_band = [t for t in totals if lo <= t <= hi]
        focus = in_band if in_band else sorted(totals, key=lambda t: (abs(t - target_ms), t))[:3]
        for total in focus:
            try:
                durations = _spread_allocate(n, total, allowed)
            except ValueError:
                continue
            dist = abs(total - target_ms)
            spread = _spread_cost(durations, allowed) if cfg.distribute_long_shots else 0.0
            cut_pref = -n if cfg.prefer_more_cuts else n
            score = (
                0 if in_band else 1,
                dist,
                cut_pref if in_band else 0,
                round(spread, 4),
                n,
                total,
            )
            if best is None or score < best[0]:
                best = (score, n, durations, total, dist, spread)

    if best is None:
        raise ValueError("在当前约束下无法生成任何合法分镜方案")

    _, n, durations, total, dist, spread = best
    shots: list[ShotPlan] = []
    cursor = 0
    for i, d in enumerate(durations):
        shots.append(ShotPlan(index=i, start_ms=cursor, duration_ms=d))
        cursor += d
    pacing = _build_pacing(shots, round(cfg.beat_interval_sec * 1000))

    diagnostics = [
        f"约束求解：枚举 1..{cfg.max_shots} 镜，允许时长 {[d / 1000 for d in allowed]}s",
        f"命中容差区间 [{lo / 1000:.2f}, {hi / 1000:.2f}]s: {'是' if lo <= total <= hi else '否'}",
        f"节奏偏好: {'多切' if cfg.prefer_more_cuts else '少切'}，长镜分散度代价 {spread:.3f}",
    ]
    if total < lo or total > hi:
        diagnostics.append("提示：约束过紧，未命中目标容差，请放宽 max_shots 或 allowed_shot_sec")

    return ScheduleReport(
        target_ms=target_ms,
        total_ms=total,
        tolerance_ms=tolerance_ms,
        in_tolerance=lo <= total <= hi,
        shot_count=n,
        constraints={
            "allowed_shot_sec": [d / 1000 for d in allowed],
            "min_shot_sec": cfg.min_shot_sec,
            "max_shots": cfg.max_shots,
            "prefer_more_cuts": cfg.prefer_more_cuts,
        },
        score_breakdown={"distance_ms": float(dist), "spread_cost": round(spread, 4)},
        diagnostics=diagnostics,
        shots=shots,
        pacing=pacing,
    )


def plan_segment_durations(
    target_total_sec: float | None = None,
    tolerance_sec: float | None = None,
    allowed_durations: list[float] | tuple[float, ...] | None = None,
    min_duration_sec: float | None = None,
    max_segments: int | None = None,
    prefer_more_cuts: bool = True,
) -> tuple[int, list[int], int]:
    """Backwards-compatible wrapper around :func:`build_schedule`.

    Returns ``(segment_count, durations_in_seconds, planned_total_seconds)``.
    Legacy callers and ``legacy/test_duration_planner.py`` work unchanged.
    """
    min_sec = 4.0 if min_duration_sec is None else float(min_duration_sec)
    allowed = [4.0, 5.0] if allowed_durations is None else [float(x) for x in allowed_durations]
    cleaned = sorted({x for x in allowed if x >= min_sec})
    if not cleaned:
        raise ValueError("allowed_durations 不能为空，且必须满足最小时长约束")
    if cleaned != [4.0, 5.0]:
        raise ValueError(f"当前仅支持 [4,5] 秒分配，实际为: {cleaned}")

    cfg = SchedulingConfig(
        target_total_sec=30.0 if target_total_sec is None else float(target_total_sec),
        tolerance_sec=2.0 if tolerance_sec is None else float(tolerance_sec),
        min_shot_sec=min_sec,
        allowed_shot_sec=tuple(cleaned),
        max_shots=10 if max_segments is None else int(max_segments),
        prefer_more_cuts=prefer_more_cuts,
    )
    report = build_schedule(cfg)
    durations = [round(s.duration_ms / 1000) for s in report.shots]
    return report.shot_count, durations, sum(durations)
