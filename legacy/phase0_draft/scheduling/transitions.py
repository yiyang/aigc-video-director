"""Deterministic transition decisions driven by pacing deltas and shot intent."""

from __future__ import annotations

from avd.domain.scene import Transition
from avd.scheduling.models import ScheduleReport


def decide_transitions(
    report: ScheduleReport,
    *,
    continuity_hints: dict[int, str] | None = None,
) -> list[Transition | None]:
    """Return one transition per shot (entry at index 0 is always None).

    ``continuity_hints`` maps a shot index to ``"tailframe_continue"`` or
    ``"hard_cut"`` to explicitly override the pacing-based decision.
    """
    hints = continuity_hints or {}
    shots = report.shots
    result: list[Transition | None] = [None]
    pacing = {p.at_ms: p for p in report.pacing}

    for i in range(1, len(shots)):
        prev, cur = shots[i - 1], shots[i]
        hint = hints.get(i)
        if hint == "tailframe_continue":
            result.append(
                Transition(kind="tailframe_continue", duration_ms=0, reason="显式尾帧续接")
            )
            continue
        if hint == "hard_cut":
            result.append(Transition(kind="hard_cut", duration_ms=0, reason="显式硬切"))
            continue

        t_prev = pacing.get(prev.start_ms)
        t_cur = pacing.get(cur.start_ms)
        delta = abs((t_cur.tension if t_cur else 0.5) - (t_prev.tension if t_prev else 0.5))
        is_climax = bool(t_cur and t_cur.label == "高潮")

        if is_climax and delta >= 0.12:
            kind, duration, reason = "wipe", 220, "进入高潮段，使用擦除强化转折"
        elif delta >= 0.18:
            kind, duration, reason = "slide_left", 180, "张力跃迁较大，使用横向滑动"
        elif cur.duration_ms >= 5000 and prev.duration_ms >= 5000:
            kind, duration, reason = "fade", 260, "连续长镜，柔和淡入避免生硬"
        else:
            kind, duration, reason = "hard_cut", 0, "张力平稳，硬切保持节奏"

        # Never let a transition exceed 20% of the incoming shot.
        duration = min(duration, cur.duration_ms // 5)
        if duration == 0:
            kind, reason = "hard_cut", "转场预算不足，退化为硬切"
        result.append(Transition(kind=kind, duration_ms=duration, reason=reason))
    return result
