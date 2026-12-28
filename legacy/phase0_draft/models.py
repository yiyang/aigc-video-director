"""Typed configuration objects for a video production project.

Every config object is immutable-by-convention (Pydantic v2) and serializable to
JSON so that a project directory is fully reproducible from its config file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONFIG_VERSION = 2


class SchedulingConfig(BaseModel):
    """Constraints for the deterministic duration / pacing planner."""

    model_config = ConfigDict(extra="forbid")

    target_total_sec: float = Field(default=30.0, gt=0)
    tolerance_sec: float = Field(default=2.0, ge=0)
    min_shot_sec: float = Field(default=4.0, gt=0)
    allowed_shot_sec: tuple[float, ...] = Field(default=(4.0, 5.0))
    max_shots: int = Field(default=10, ge=1)
    prefer_more_cuts: bool = True
    beat_interval_sec: float = Field(default=2.0, gt=0)
    distribute_long_shots: bool = True

    @field_validator("allowed_shot_sec")
    @classmethod
    def validate_allowed(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        cleaned = tuple(sorted({round(float(v), 3) for v in value if v > 0}))
        if not cleaned:
            raise ValueError("allowed_shot_sec 不能为空且必须为正数")
        return cleaned

    @model_validator(mode="after")
    def check_consistency(self) -> SchedulingConfig:
        if any(v < self.min_shot_sec for v in self.allowed_shot_sec):
            raise ValueError("allowed_shot_sec 中存在小于 min_shot_sec 的值")
        if self.tolerance_sec >= self.target_total_sec:
            raise ValueError("tolerance_sec 必须小于 target_total_sec")
        return self


class RenderConfig(BaseModel):
    """Canvas and vector rendering settings."""

    model_config = ConfigDict(extra="forbid")

    width: int = Field(default=1080, ge=64, le=7680)
    height: int = Field(default=1920, ge=64, le=7680)
    fps: int = Field(default=30, ge=1, le=120)
    backend: Literal["svg", "canvas", "webgl"] = "svg"
    font_family: str = "Noto Sans CJK SC, PingFang SC, Microsoft YaHei, sans-serif"
    fallback_fonts: tuple[str, ...] = ("DejaVu Sans", "sans-serif")
    background: str = "#0B1020"
    foreground: str = "#F5F7FA"
    anti_alias: bool = True
    pixel_ratio: int = Field(default=1, ge=1, le=4)

    @property
    def aspect_ratio(self) -> str:
        from math import gcd

        g = gcd(self.width, self.height)
        return f"{self.width // g}:{self.height // g}"


class AudioConfig(BaseModel):
    """TTS, alignment and mixing settings."""

    model_config = ConfigDict(extra="forbid")

    tts_backend: Literal["silent", "edge", "volc"] = "silent"
    voice: str = "zh-CN-XiaoxiaoNeural"
    speed: float = Field(default=1.0, ge=0.5, le=2.5)
    sample_rate: int = Field(default=24000, ge=8000, le=96000)
    channels: int = Field(default=1, ge=1, le=8)
    tts_unit: Literal["block", "sentence", "act"] = "block"
    block_chars: int = Field(default=220, ge=20)
    bgm_path: str | None = None
    bgm_gain_db: float = Field(default=-18.0, ge=-60.0, le=12.0)
    target_lufs: float = Field(default=-16.0, ge=-40.0, le=-6.0)
    align_tolerance_ms: float = Field(default=80.0, ge=0.0)


class ComposeConfig(BaseModel):
    """ffmpeg encoding and QC settings."""

    model_config = ConfigDict(extra="forbid")

    container: Literal["mp4", "mkv", "webm"] = "mp4"
    video_codec: Literal["libx264", "libx265", "h264_nvenc"] = "libx264"
    audio_codec: Literal["aac", "libopus", "none"] = "aac"
    crf: int = Field(default=18, ge=0, le=51)
    preset: Literal["ultrafast", "veryfast", "faster", "fast", "medium", "slow"] = "fast"
    pix_fmt: str = "yuv420p"
    movflags: str = "+faststart"
    max_black_frame_sec: float = Field(default=0.5, ge=0.0)
    min_audio_rms_db: float = Field(default=-55.0, le=0.0)


class StorageConfig(BaseModel):
    """Persistence and asset deduplication settings."""

    model_config = ConfigDict(extra="forbid")

    db_path: str = "work/avd.sqlite3"
    asset_dir: str = "work/assets"
    cache_dir: str = "work/cache"
    render_dir: str = "work/render"
    output_dir: str = "output"
    hash_algorithm: Literal["sha256", "blake2b"] = "sha256"
    wal_mode: bool = True


class BackendConfig(BaseModel):
    """Optional model backends; deterministic core never requires them."""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["none", "ark", "openai_compatible"] = "none"
    api_base: str | None = None
    chat_model: str | None = None
    tts_model: str | None = None
    image_model: str | None = None
    video_model: str | None = None
    timeout_sec: float = Field(default=60.0, gt=0)
    max_retries: int = Field(default=3, ge=0)


class ProjectConfig(BaseModel):
    """Top-level configuration for one video production project."""

    model_config = ConfigDict(extra="forbid")

    config_version: int = CONFIG_VERSION
    name: str = Field(min_length=1, max_length=120)
    title: str = ""
    preset: str = "portrait_1080x1920"
    scheduling: SchedulingConfig = Field(default_factory=SchedulingConfig)
    render: RenderConfig = Field(default_factory=RenderConfig)
    audio: AudioConfig = Field(default_factory=AudioConfig)
    compose: ComposeConfig = Field(default_factory=ComposeConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    backends: BackendConfig = Field(default_factory=BackendConfig)
    tags: dict[str, str] = Field(default_factory=dict)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, raw: str) -> ProjectConfig:
        return cls.model_validate_json(raw)


def load_config(path: str | Path, *, env_prefix: str = "AVD_") -> ProjectConfig:
    """Load a project config from JSON and overlay environment overrides.

    Supported env overrides (flat, dot-free):
      AVD_RENDER_WIDTH, AVD_RENDER_HEIGHT, AVD_AUDIO_TTS_BACKEND, ...
    """
    data: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    if "config_version" in data and data["config_version"] < CONFIG_VERSION:
        from avd.config.migrate import migrate_config

        data = migrate_config(data)
    cfg = ProjectConfig.model_validate(data)

    for section_name in ("scheduling", "render", "audio", "compose", "storage", "backends"):
        section = getattr(cfg, section_name)
        for field_name in type(section).model_fields:
            env_key = f"{env_prefix}{section_name.upper()}_{field_name.upper()}"
            if env_key in os.environ:
                raw = os.environ[env_key]
                current = getattr(section, field_name)
                if isinstance(current, bool):
                    value: Any = raw.strip().lower() in ("1", "true", "yes", "on")
                elif isinstance(current, int):
                    value = int(raw)
                elif isinstance(current, float):
                    value = float(raw)
                elif isinstance(current, (tuple, list)):
                    value = [float(part) for part in raw.split(",") if part.strip()]
                elif current is None:
                    value = raw
                else:
                    value = raw
                setattr(section, field_name, value)
    return cfg


def save_config(cfg: ProjectConfig, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(cfg.to_json() + "\n", encoding="utf-8")
    return target
