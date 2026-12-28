"""剧本 → 结构化分镜：三幕剧确定性拆解 + 可选 LLM 增强 + 质量检查。"""

from __future__ import annotations

import hashlib
import re
from typing import Protocol

from aigc_director.domain.enums import RhythmStyle, ShotKind, TransitionKind
from aigc_director.domain.errors import ScriptError
from aigc_director.domain.models import QualityIssue, QualityReport, Shot, Storyboard, StoryInput
from aigc_director.script.llm import ScriptLLM
from aigc_director.script.styles import get_style
from aigc_director.timeline.planner import DurationPlan, plan_duration

STOP_CHARS = set("的了是在和与及把被给对从向为着过都很也就要会能可不这那我你他她它们之以其而但并则")

SYSTEM_PROMPT = (
    "你是短视频分镜导演。把用户故事拆成连续分镜，严格三幕剧结构（建置→冲突→高潮/反转→收束）。"
    "输出 JSON 对象：overall_title(str), plot_twist(str), shots(list of object)，"
    "每个 shot 含 title, golden_hook, visual_prompt, narration(list[str]), keywords(list[str]), layout(str)。"
    "所有 visual_prompt 必须包含『无文字，纯画面』，不得出现任何画面内文字。"
)


def split_sentences(text: str) -> list[str]:
    """确定性中文/英文拆句，返回去空白的非空句列表。"""
    parts = re.split(r"[。！？!?；;\n]+", text)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p.strip()]


def extract_keywords(text: str, limit: int = 6) -> list[str]:
    """无外部分词依赖的确定性关键词抽取：连续汉字/词组按频率与位置排序。"""
    chunks = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]{2,6}", text)
    scored: dict[str, float] = {}
    for chunk in chunks:
        for size in (4, 3, 2):
            for i in range(len(chunk) - size + 1):
                frag = chunk[i : i + size]
                if set(frag) <= STOP_CHARS:
                    continue
                scored[frag] = scored.get(frag, 0.0) + size * (1.0 / (1 + i * 0.15))
    ranked = sorted(scored.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))
    chosen: list[str] = []
    for word, _ in ranked:
        if any(word in existing or existing in word for existing in chosen):
            continue
        chosen.append(word)
        if len(chosen) >= limit:
            break
    return chosen or ["故事", "画面"]


def _project_id(input_text: str) -> str:
    return hashlib.sha256(input_text.encode("utf-8")).hexdigest()[:12]


def _layout_for_kind(kind: ShotKind, index: int) -> str:
    return {
        ShotKind.ESTABLISHING: "narrative",
        ShotKind.DETAIL: "split",
        ShotKind.CONFLICT: "diagonal",
        ShotKind.REVEAL: "focus",
        ShotKind.CLOSING: "pyramid",
    }[kind] if kind != ShotKind.ESTABLISHING else ("narrative" if index % 2 == 0 else "diagonal")


class StoryboardComposer:
    def __init__(self, llm: ScriptLLM | None = None) -> None:
        self.llm = llm

    def compose(
        self,
        story: StoryInput,
        plan: DurationPlan | None = None,
    ) -> Storyboard:
        style = get_style(story.style)
        plan = plan or plan_duration(
            target_total_sec=story.target_duration_sec,
            tolerance_sec=story.tolerance_sec,
            max_segments=story.max_segments,
            prefer_more_cuts=story.rhythm_style is RhythmStyle.MANJU,
        )
        n = plan.segment_count

        payload: dict[str, object] | None = None
        if self.llm is not None:
            try:
                payload = self.llm.complete_json(
                    SYSTEM_PROMPT,
                    f"故事梗概：{story.summary}\n剧本提示词：{story.script_prompt or ''}"
                    f"\n角色：{story.characters or '未指定'}\n视觉风格：{style.name}\n分镜数：{n}",
                )
            except Exception:  # noqa: BLE001 - LLM 为增强项，失败必须降级确定性路径
                payload = None

        if payload is not None and self._valid_llm_payload(payload, n):
            return self._from_llm(story, style.key, plan, payload)
        return self._deterministic(story, style.key, plan)

    @staticmethod
    def _valid_llm_payload(payload: dict[str, object], n: int) -> bool:
        shots = payload.get("shots")
        return (
            isinstance(shots, list)
            and len(shots) == n
            and all(isinstance(s, dict) and s.get("title") and s.get("golden_hook") for s in shots)
        )

    @staticmethod
    def _from_llm(
        story: StoryInput,
        style_key: str,
        plan: DurationPlan,
        payload: dict[str, object],
    ) -> Storyboard:
        style = get_style(style_key)
        raw_shots = payload["shots"]
        assert isinstance(raw_shots, list)
        shots: list[Shot] = []
        for idx, (raw, duration) in enumerate(zip(raw_shots, plan.durations, strict=True), 1):
            assert isinstance(raw, dict)
            title = str(raw.get("title") or f"镜头 {idx}")
            hook = str(raw.get("golden_hook") or title)
            visual = str(raw.get("visual_prompt") or hook)
            if "无文字" not in visual:
                visual = f"{visual}，无文字，纯画面"
            if style.prompt.split("，")[0] not in visual:
                visual = f"{style.prompt}；{visual}"
            narration = [str(x) for x in (raw.get("narration") or []) if str(x).strip()] or [hook]
            keywords = [str(x) for x in (raw.get("keywords") or []) if str(x).strip()] or extract_keywords(hook)
            shots.append(
                Shot(
                    number=idx,
                    title=title[:120],
                    golden_hook=hook[:240],
                    visual_prompt=f"{visual[:1800]}，{style.prompt}",
                    narration=narration,
                    keywords=keywords[:8],
                    kind=_kind_for_position(idx, len(raw_shots)),
                    duration_sec=duration,
                    layout=str(raw.get("layout") or "narrative"),
                    style_key=style_key,
                    transition=TransitionKind.HARD_CUT,
                )
            )
        _assign_transitions(shots, story.rhythm_style)
        return Storyboard(
            project_id=_project_id(f"{story.script_prompt}:{story.seed}"),
            overall_title=str(payload.get("overall_title") or story.theme)[:120],
            plot_twist=str(payload.get("plot_twist") or split_sentences(story.summary)[-1])[:240],
            style_key=style_key,
            rhythm_style=story.rhythm_style,
            aspect_ratio=story.aspect_ratio,
            shots=shots,
        )

    @staticmethod
    def _deterministic(story: StoryInput, style_key: str, plan: DurationPlan) -> Storyboard:
        style = get_style(style_key)
        sentences = split_sentences(story.script_prompt or story.summary)
        if story.theme and story.theme not in " ".join(sentences):
            sentences = [story.theme, *sentences]
        if not sentences:
            raise ScriptError("故事文本为空，无法生成分镜")

        n = plan.segment_count
        # 确定性铺满句子；句子不足时按幕循环并变换视角词
        lines = [sentences[i % len(sentences)] for i in range(n)]
        shots: list[Shot] = []
        for idx, (line, duration) in enumerate(zip(lines, plan.durations, strict=True), 1):
            kind = _kind_for_position(idx, n)
            keywords = extract_keywords(line)
            if story.characters and idx <= 2:
                keywords = extract_keywords(f"{line} {story.characters}")[:6]
            visual = (
                f"{style.prompt}；画面主体：{line[:90]}；"
                f"关键意象：{'、'.join(keywords[:4])}；构图：{_composition_hint(kind)}；无文字，纯画面"
            )
            narration = split_sentences(line)[:2] or [line]
            shots.append(
                Shot(
                    number=idx,
                    title=f"{_ACT_LABEL[kind]}{line[:24]}",
                    golden_hook=line[:180],
                    visual_prompt=visual[:2000],
                    narration=narration,
                    keywords=keywords,
                    kind=kind,
                    duration_sec=duration,
                    layout=_layout_for_kind(kind, idx),
                    style_key=style_key,
                    transition=TransitionKind.HARD_CUT,
                )
            )
        _assign_transitions(shots, story.rhythm_style)
        return Storyboard(
            project_id=_project_id(f"{story.script_prompt}:{story.seed}"),
            overall_title=story.theme[:120],
            plot_twist=sentences[-1][:240],
            style_key=style_key,
            rhythm_style=story.rhythm_style,
            aspect_ratio=story.aspect_ratio,
            shots=shots,
        )


_ACT_LABEL = {
    ShotKind.ESTABLISHING: "【建置】",
    ShotKind.DETAIL: "【铺垫】",
    ShotKind.CONFLICT: "【冲突】",
    ShotKind.REVEAL: "【反转】",
    ShotKind.CLOSING: "【收束】",
}


def _kind_for_position(index: int, total: int) -> ShotKind:
    ratio = index / max(1, total)
    if index == 1:
        return ShotKind.ESTABLISHING
    if index == total:
        return ShotKind.CLOSING
    if ratio < 0.30:
        return ShotKind.DETAIL
    if ratio < 0.75:
        return ShotKind.CONFLICT
    return ShotKind.REVEAL


def _composition_hint(kind: ShotKind) -> str:
    return {
        ShotKind.ESTABLISHING: "远景建立空间与氛围",
        ShotKind.DETAIL: "近景聚焦物件与神情",
        ShotKind.CONFLICT: "低机位动势倾斜构图",
        ShotKind.REVEAL: "中心对称焦点揭示",
        ShotKind.CLOSING: "缓慢拉远留白收束",
    }[kind]


def _assign_transitions(shots: list[Shot], rhythm: RhythmStyle) -> None:
    """按镜头意象连续度与节奏风格决定硬切或尾帧续接。"""
    for prev, cur in zip(shots[:-1], shots[1:], strict=True):
        shared = set(prev.keywords) & set(cur.keywords)
        if rhythm is RhythmStyle.MOVIE or (shared and cur.kind in (ShotKind.CONFLICT, ShotKind.REVEAL)):
            cur.transition = TransitionKind.TAILFRAME_CONTINUE
            cur.transition_reason = (
                f"共享意象：{'、'.join(sorted(shared)[:3])}" if shared else "电影节奏保持镜头连续性"
            )
        else:
            cur.transition = TransitionKind.HARD_CUT
            cur.transition_reason = "节奏切换或场景跳跃"


def validate_storyboard(
    storyboard: Storyboard,
    target_duration_sec: int = 30,
    tolerance_sec: int = 2,
    in_tolerance: bool = True,
) -> QualityReport:
    """规则质检：无文字约束、时长容差、钩子覆盖、节奏分布与多样性。"""
    issues: list[QualityIssue] = []
    shots = storyboard.shots

    for shot in shots:
        if "无文字" not in shot.visual_prompt and "no text" not in shot.visual_prompt.lower():
            issues.append(QualityIssue(
                code="TEXT_IN_FRAME", severity="error",
                message="分镜画面未声明无文字", shot_number=shot.number,
            ))
        if not shot.golden_hook.strip():
            issues.append(QualityIssue(
                code="EMPTY_HOOK", severity="error",
                message="缺少黄金钩子", shot_number=shot.number,
            ))
        if shot.duration_sec < 4:
            issues.append(QualityIssue(
                code="SHORT_SHOT", severity="warning",
                message=f"单镜 {shot.duration_sec}s 低于 4s 下限", shot_number=shot.number,
            ))

    total = storyboard.total_duration_sec
    if in_tolerance and abs(total - target_duration_sec) > tolerance_sec:
        issues.append(QualityIssue(
            code="DURATION_BAND", severity="warning",
            message=f"总时长 {total}s 偏离目标 {target_duration_sec}±{tolerance_sec}s",
        ))

    kinds = {s.kind for s in shots}
    if len(kinds) < 3:
        issues.append(QualityIssue(
            code="FLAT_RHYTHM", severity="warning", message="镜头类型单一，三幕节奏不足"
        ))

    all_keywords = {kw for s in shots for kw in s.keywords}
    if len(all_keywords) < max(3, len(shots)):
        issues.append(QualityIssue(
            code="LOW_DIVERSITY", severity="info", message="关键词覆盖偏窄，画面可能重复"
        ))

    narration_lines = sum(len(s.narration) for s in shots)
    density = narration_lines / max(1, total / 30.0)
    metrics = {
        "shot_count": float(len(shots)),
        "total_duration_sec": float(total),
        "unique_kinds": float(len(kinds)),
        "unique_keywords": float(len(all_keywords)),
        "narration_density": round(density, 2),
        "tailframe_ratio": round(
            sum(1 for s in shots if s.transition is TransitionKind.TAILFRAME_CONTINUE) / max(1, len(shots) - 1), 2
        ),
    }
    penalty = sum(12 if i.severity == "error" else 4 if i.severity == "warning" else 1 for i in issues)
    score = max(0.0, 100.0 - penalty)
    return QualityReport(
        score=score,
        passed=not any(i.severity == "error" for i in issues),
        issues=issues,
        metrics=metrics,
    )
