"""时间轴装配、十字线对照与 SRT 字幕。"""

from __future__ import annotations

from aigc_director.domain.errors import PlanningError
from aigc_director.domain.models import Shot, Storyboard, Timeline, TimelineEntry
from aigc_director.timeline.planner import DurationPlan


def format_srt_time(ms: int) -> str:
    """毫秒转 SRT 时间码 HH:MM:SS,mmm。"""
    if ms < 0:
        raise ValueError("SRT 时间码不得为负")
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def subtitle_for_shot(shot: Shot) -> str:
    """旁白优先，退化到黄金钩子，并限制每行长度。"""
    text = " ".join(shot.narration) if shot.narration else shot.golden_hook
    return text.strip().replace("\n", " ")[:180]


def build_timeline(
    storyboard: Storyboard,
    plan: DurationPlan | None = None,
    fps: int = 24,
    target_duration_sec: int = 30,
    tolerance_sec: int = 2,
) -> Timeline:
    """把分镜按规划时长装配成无空洞、无重叠的毫秒时间轴。"""
    if not storyboard.shots:
        raise PlanningError("分镜列表不能为空")
    if plan is not None and plan.segment_count != len(storyboard.shots):
        raise PlanningError(
            f"时长规划的镜头数({plan.segment_count})与分镜数({len(storyboard.shots)})不一致"
        )
    durations = list(plan.durations) if plan else [s.duration_sec for s in storyboard.shots]

    entries: list[TimelineEntry] = []
    cursor = 0
    for shot, duration in zip(storyboard.shots, durations, strict=True):
        duration_ms = int(duration) * 1000
        if duration_ms <= 0:
            raise PlanningError(f"镜头 {shot.number} 时长非法: {duration}")
        entries.append(
            TimelineEntry(
                shot_number=shot.number,
                start_ms=cursor,
                end_ms=cursor + duration_ms,
                duration_ms=duration_ms,
                transition=shot.transition,
                subtitle=subtitle_for_shot(shot),
            )
        )
        cursor += duration_ms

    return Timeline(
        fps=fps,
        entries=entries,
        target_duration_sec=target_duration_sec,
        tolerance_sec=tolerance_sec,
    )


def render_srt(timeline: Timeline) -> str:
    """输出标准 SRT 文本，按镜头一条。"""
    blocks: list[str] = []
    for idx, entry in enumerate(timeline.entries, 1):
        if not entry.subtitle:
            continue
        blocks.append(
            f"{idx}\n"
            f"{format_srt_time(entry.start_ms)} --> {format_srt_time(entry.end_ms)}\n"
            f"{entry.subtitle}\n"
        )
    return "\n".join(blocks)


def positions_for_style(layout: str, count: int) -> list[tuple[float, float]]:
    """给定布局与元素数量，返回画布内的归一化锚点（供矢量渲染复用）。"""
    presets: dict[str, list[tuple[float, float]]] = {
        "narrative": [(0.5, 0.34), (0.5, 0.68)],
        "split": [(0.28, 0.5), (0.72, 0.5)],
        "diagonal": [(0.24, 0.26), (0.76, 0.74)],
        "focus": [(0.5, 0.5)],
        "pyramid": [(0.5, 0.24), (0.27, 0.68), (0.73, 0.68)],
    }
    base = presets.get(layout, presets["narrative"])
    if count <= len(base):
        return base[:count]
    return [base[i % len(base)] for i in range(count)]
