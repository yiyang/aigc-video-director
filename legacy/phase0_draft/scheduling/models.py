"""Data structures for scheduling decisions and their explanations."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ShotPlan(BaseModel):
    """One planned shot on the timeline."""

    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0)
    start_ms: int = Field(ge=0)
    duration_ms: int = Field(gt=0)
    pacing_weight: float = Field(default=1.0, gt=0)
    beat_aligned: bool = False

    @property
    def end_ms(self) -> int:
        return self.start_ms + self.duration_ms


class PacingPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at_ms: int = Field(ge=0)
    tension: float = Field(ge=0.0, le=1.0)
    label: str = ""


class ScheduleReport(BaseModel):
    """Human-readable explanation of how the schedule was chosen."""

    model_config = ConfigDict(extra="forbid")
    target_ms: int
    total_ms: int
    tolerance_ms: int
    in_tolerance: bool
    shot_count: int
    constraints: dict[str, object] = Field(default_factory=dict)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    diagnostics: list[str] = Field(default_factory=list)
    shots: list[ShotPlan] = Field(default_factory=list)
    pacing: list[PacingPoint] = Field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"目标 {self.target_ms / 1000:.2f}s ±{self.tolerance_ms / 1000:.2f}s → 实际 {self.total_ms / 1000:.2f}s",
            f"镜头数 {self.shot_count}，命中容差: {'是' if self.in_tolerance else '否'}",
        ]
        lines.extend(f"  - {d}" for d in self.diagnostics)
        return "\n".join(lines)
