"""强类型领域模型，所有不变量在构造时校验。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from aigc_director.domain.enums import (
    AspectRatio,
    AssetKind,
    JobStatus,
    RhythmStyle,
    ShotKind,
    TransitionKind,
)

NO_TEXT_TERMS = ("文字", "字幕", "水印", "logo", "标语", "标牌文字", "字幕条")


class StoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=8000)
    characters: str | None = None
    style: str = "cinematic"
    output_name: str | None = None
    script_prompt: str | None = None
    rhythm_style: RhythmStyle = RhythmStyle.MANJU
    target_duration_sec: int = Field(default=30, ge=4, le=600)
    tolerance_sec: int = Field(default=2, ge=0, le=60)
    max_segments: int = Field(default=10, ge=1, le=120)
    aspect_ratio: AspectRatio = AspectRatio.VERTICAL
    force_no_audio: bool = False
    auto_mode: bool = False
    seed: int = 2026

    @field_validator("output_name")
    @classmethod
    def safe_output_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = "".join(c if c.isalnum() or c in "-_" else "_" for c in value.strip())
        if not cleaned:
            raise ValueError("output_name 不能全为非法字符")
        return cleaned[:80]

    @model_validator(mode="after")
    def effective_prompt(self) -> StoryInput:
        if not self.script_prompt:
            self.script_prompt = f"{self.theme}。{self.summary}"
        return self


class VisualStyle(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    name: str
    prompt: str
    keywords: tuple[str, ...]
    palette: tuple[str, ...] = Field(min_length=3)
    accent: str
    grain: float = Field(default=0.08, ge=0.0, le=1.0)

    @field_validator("prompt")
    @classmethod
    def no_text_in_prompt(cls, value: str) -> str:
        for term in NO_TEXT_TERMS:
            if term in value and "无文字" not in value:
                raise ValueError(f"视觉提示词必须声明无文字，发现: {term}")
        return value


class Shot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=120)
    golden_hook: str = Field(min_length=1, max_length=240)
    visual_prompt: str = Field(min_length=1, max_length=2000)
    narration: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    kind: ShotKind = ShotKind.DETAIL
    duration_sec: int = Field(default=4, ge=1, le=60)
    transition: TransitionKind = TransitionKind.HARD_CUT
    transition_reason: str | None = None
    layout: str = "narrative"
    style_key: str = "cinematic"

    @field_validator("visual_prompt")
    @classmethod
    def enforce_no_text(cls, value: str) -> str:
        lowered = value.lower()
        if "无文字" not in value and "no text" not in lowered:
            return f"{value}，无文字，纯画面"
        return value

    @field_validator("narration")
    @classmethod
    def non_empty_lines(cls, value: list[str]) -> list[str]:
        return [line.strip() for line in value if line.strip()]


class Storyboard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    overall_title: str
    plot_twist: str
    style_key: str
    rhythm_style: RhythmStyle
    aspect_ratio: AspectRatio
    shots: list[Shot] = Field(min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def contiguous_numbers(self) -> Storyboard:
        expected = list(range(1, len(self.shots) + 1))
        actual = [s.number for s in self.shots]
        if actual != expected:
            raise ValueError(f"分镜编号必须连续从 1 开始，实际: {actual}")
        return self

    @property
    def total_duration_sec(self) -> int:
        return sum(s.duration_sec for s in self.shots)


class TimelineEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    shot_number: int = Field(ge=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    duration_ms: int = Field(gt=0)
    transition: TransitionKind = TransitionKind.HARD_CUT
    subtitle: str = ""

    @model_validator(mode="after")
    def consistent(self) -> TimelineEntry:
        if self.end_ms - self.start_ms != self.duration_ms:
            raise ValueError("时间轴区间与时长不一致")
        return self


class Timeline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fps: int = Field(default=24, ge=1, le=120)
    entries: list[TimelineEntry] = Field(min_length=1)
    target_duration_sec: int = Field(default=30, ge=1)
    tolerance_sec: int = Field(default=2, ge=0)

    @model_validator(mode="after")
    def continuous(self) -> Timeline:
        cursor = 0
        for i, e in enumerate(self.entries, 1):
            if e.shot_number != i:
                raise ValueError(f"时间轴镜头编号不连续: {e.shot_number} != {i}")
            if e.start_ms != cursor:
                raise ValueError(f"时间轴存在空洞或重叠: {e.start_ms} != {cursor}")
            cursor = e.end_ms
        return self

    @property
    def total_ms(self) -> int:
        return self.entries[-1].end_ms

    @property
    def total_sec(self) -> float:
        return self.total_ms / 1000.0

    @property
    def in_tolerance(self) -> bool:
        return abs(self.total_sec - self.target_duration_sec) <= self.tolerance_sec

    def at(self, ms: int) -> TimelineEntry:
        """给定毫秒时刻所在的镜头。"""
        if ms < 0 or ms >= self.total_ms:
            raise ValueError(f"时刻 {ms}ms 超出时间轴范围 [0, {self.total_ms})")
        for entry in self.entries:
            if entry.start_ms <= ms < entry.end_ms:
                return entry
        raise AssertionError("unreachable")


class Asset(BaseModel):
    model_config = ConfigDict(frozen=True)

    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    kind: AssetKind
    path: str
    size_bytes: int = Field(ge=0)
    mime: str
    width: int | None = None
    height: int | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)


class QualityIssue(BaseModel):
    code: str
    severity: str = Field(pattern=r"^(info|warning|error)$")
    message: str
    shot_number: int | None = None


class QualityReport(BaseModel):
    score: float = Field(ge=0.0, le=100.0)
    passed: bool
    issues: list[QualityIssue] = Field(default_factory=list)
    metrics: dict[str, float] = Field(default_factory=dict)


class RenderArtifact(BaseModel):
    kind: AssetKind
    path: str
    size_bytes: int = 0
    duration_ms: int | None = None


class JobRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    status: JobStatus = JobStatus.CREATED
    stage: str = "created"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    input: StoryInput
    storyboard: Storyboard | None = None
    timeline: Timeline | None = None
    quality: QualityReport | None = None
    artifacts: list[RenderArtifact] = Field(default_factory=list)
    error: str | None = None
    events: list[str] = Field(default_factory=list)

    def transition(self, status: JobStatus, stage: str | None = None, note: str | None = None) -> None:
        allowed = {
            JobStatus.CREATED: {JobStatus.PLANNED, JobStatus.FAILED, JobStatus.CANCELLED},
            JobStatus.PLANNED: {JobStatus.STORYBOARDED, JobStatus.FAILED, JobStatus.CANCELLED},
            JobStatus.STORYBOARDED: {JobStatus.RENDERING, JobStatus.FAILED, JobStatus.CANCELLED},
            JobStatus.RENDERING: {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED},
            JobStatus.COMPLETED: set(),
            JobStatus.FAILED: set(),
            JobStatus.CANCELLED: set(),
        }
        if status not in allowed[self.status]:
            raise ValueError(f"非法状态迁移: {self.status} -> {status}")
        self.status = status
        self.stage = stage or status.value
        self.updated_at = datetime.now(UTC)
        if note:
            self.events.append(f"{self.updated_at.isoformat()} {self.stage}: {note}")
