"""Core scene DSL entities.

All temporal values are integer milliseconds to guarantee deterministic,
reproducible output and avoid floating-point drift across renders.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from avd.config.models import ShotSource
from avd.domain.tokens import StyleTokens

Easing = Literal["linear", "ease_in", "ease_out", "ease_in_out", "step"]
ElementKind = Literal["text", "rect", "circle", "line", "polyline", "image", "chart", "badge"]
TrackKind = Literal["visual", "overlay", "audio", "subtitle"]


class Keyframe(BaseModel):
    """Animated property value at a relative time within an element's clip."""

    model_config = ConfigDict(extra="forbid")
    at_ms: int = Field(ge=0)
    opacity: float | None = Field(default=None, ge=0.0, le=1.0)
    x: float | None = None
    y: float | None = None
    scale: float | None = Field(default=None, gt=0)
    rotation_deg: float | None = None
    easing: Easing = "ease_in_out"


class Animation(BaseModel):
    """Named reusable keyframe sequence."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    loop: bool = False
    keyframes: list[Keyframe] = Field(min_length=1)

    @field_validator("keyframes")
    @classmethod
    def sorted_unique(cls, frames: list[Keyframe]) -> list[Keyframe]:
        frames = sorted(frames, key=lambda k: k.at_ms)
        for prev, nxt in zip(frames, frames[1:]):
            if prev.at_ms == nxt.at_ms:
                raise ValueError("关键帧时间点不能重复")
        return frames


class Element(BaseModel):
    """A single drawable object inside a clip.

    ``z`` controls paint order: lower values are drawn first (further back).
    Elements sharing a ``z`` keep their insertion order, so a shot can layer
    an image behind a vector card without relying on id spelling.
    """

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    kind: ElementKind
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    text: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    color: str | None = None
    stroke: str | None = None
    stroke_width: float = Field(default=0.0, ge=0.0)
    radius: float = Field(default=0.0, ge=0.0)
    font_token: str = "body"
    font_size: int | None = Field(default=None, ge=6, le=512)
    align: Literal["left", "center", "right"] = "left"
    asset_id: str | None = None
    keyframes: list[Keyframe] = Field(default_factory=list)
    appear_ms: int = Field(default=0, ge=0)
    disappear_ms: int | None = Field(default=None, ge=0)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    z: int = Field(default=0)

    @model_validator(mode="after")
    def check_timing(self) -> Element:
        if self.disappear_ms is not None and self.disappear_ms < self.appear_ms:
            raise ValueError(f"元素 {self.id}: disappear_ms 不能早于 appear_ms")
        for kf in self.keyframes:
            if kf.at_ms < self.appear_ms:
                raise ValueError(f"元素 {self.id}: 关键帧早于 appear_ms")
            if self.disappear_ms is not None and kf.at_ms > self.disappear_ms:
                raise ValueError(f"元素 {self.id}: 关键帧晚于 disappear_ms")
        return self


class Shot(BaseModel):
    """Editable storyboard unit between script and timeline clips.

    ``source`` declares which of the three peer production routes renders it:
    vector (code-drawn), stock (real footage), or generated (AI, snapshot adopted).

    A shot may also *mix* sources: ``background_asset_id`` places a real or
    AI-generated image behind the vector layer, so one shot can carry both
    atmosphere (a photo) and precision (an infographic) at once.
    """

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    title: str = ""
    narration_ids: list[str] = Field(default_factory=list)
    source: ShotSource = "vector"
    intent: str = ""
    template: str = "narration_card"
    params: dict[str, Any] = Field(default_factory=dict)
    asset_id: str | None = None
    snapshot_id: str | None = None
    background_asset_id: str | None = None
    background_opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    background_scrim: float = Field(default=0.0, ge=0.0, le=1.0)
    order: int = 0
    locked: bool = False


class Clip(BaseModel):
    """A time-bounded unit on one track."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    shot_id: str | None = None
    source: ShotSource = "vector"
    start_ms: int = Field(ge=0)
    duration_ms: int = Field(gt=0)
    elements: list[Element] = Field(default_factory=list)
    narration_ids: list[str] = Field(default_factory=list)
    asset_id: str | None = None
    snapshot_id: str | None = None
    content_hash: str | None = None
    transition: Transition | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def end_ms(self) -> int:
        return self.start_ms + self.duration_ms


class Transition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["hard_cut", "fade", "slide_left", "slide_up", "wipe", "tailframe_continue"] = "hard_cut"
    duration_ms: int = Field(default=0, ge=0)
    reason: str | None = None

    @model_validator(mode="after")
    def check(self) -> Transition:
        if self.kind != "hard_cut" and self.duration_ms <= 0:
            raise ValueError("非硬切转场必须有正的 duration_ms")
        return self


class Track(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    kind: TrackKind
    name: str = ""
    clips: list[Clip] = Field(default_factory=list)
    muted: bool = False
    locked: bool = False

    @field_validator("clips")
    @classmethod
    def no_overlap(cls, clips: list[Clip]) -> list[Clip]:
        ordered = sorted(clips, key=lambda c: (c.start_ms, c.id))
        for prev, nxt in zip(ordered, ordered[1:], strict=False):
            if prev.end_ms > nxt.start_ms:
                raise ValueError(f"轨道内片段重叠: {prev.id} 与 {nxt.id}")
        return ordered


class NarrationLine(BaseModel):
    """One spoken line aligned to the timeline."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    voice: str | None = None
    emphasis: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check(self) -> NarrationLine:
        if self.end_ms <= self.start_ms:
            raise ValueError(f"旁白 {self.id}: end_ms 必须大于 start_ms")
        return self


class Asset(BaseModel):
    """Content-addressed media asset or adopted AI snapshot."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    path: str
    sha256: str = Field(min_length=32)
    mime_type: str = "application/octet-stream"
    size_bytes: int = Field(default=0, ge=0)
    source: ShotSource = "stock"
    snapshot_of: str | None = None
    prompt: str | None = None
    model: str | None = None
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    created_at: str | None = None
    tags: list[str] = Field(default_factory=list)


class StyleSheet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tokens: dict[str, dict[str, str]] = Field(default_factory=dict)
    active: str = "default"


class Scene(BaseModel):
    """A labeled section of the timeline (act / chapter)."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    name: str = ""
    start_ms: int = Field(ge=0)
    duration_ms: int = Field(gt=0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def end_ms(self) -> int:
        return self.start_ms + self.duration_ms


class Project(BaseModel):
    """Top-level scene-DSL document — the single source of truth for a render."""

    model_config = ConfigDict(extra="forbid")
    schema_version: int = 1
    id: str = Field(default="untitled", min_length=1)
    name: str = Field(default="untitled", min_length=1)
    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    fps: int = Field(default=30, gt=0)
    config_path: str = "project.json"
    style: StyleTokens = Field(default_factory=StyleTokens)
    script: str = ""
    shots: list[Shot] = Field(default_factory=list)
    tracks: list[Track] = Field(default_factory=list)
    scenes: list[Scene] = Field(default_factory=list)
    narrations: list[NarrationLine] = Field(default_factory=list)
    assets: dict[str, Asset] = Field(default_factory=dict)
    animations: dict[str, Animation] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def duration_ms(self) -> int:
        return max((c.end_ms for t in self.tracks for c in t.clips), default=0)

    def find_clip(self, clip_id: str) -> Clip | None:
        for track in self.tracks:
            for clip in track.clips:
                if clip.id == clip_id:
                    return clip
        return None
