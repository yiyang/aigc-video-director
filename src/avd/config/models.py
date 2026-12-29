"""Typed configuration for a voice-first, editable video production project.

Design constraints (see PRODUCT.md):
  - no fixed 30-second target, no 4/5-second shot restriction
  - timeline is derived from narration + word alignment
  - vector / stock / generated sources are peers under one shot interface
  - deterministic: JSON-serializable, no hidden state
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONFIG_VERSION = 3
ShotSource = Literal["vector", "stock", "generated"]


class TimelineConfig(BaseModel):
    """Voice-first timeline derivation rules."""

    model_config = ConfigDict(extra="forbid")

    voice_first: bool = True
    align_tolerance_ms: float = Field(default=80.0, ge=0.0)
    shot_padding_ms: int = Field(default=120, ge=0, le=2000)
    min_shot_ms: int = Field(default=700, ge=100, le=10000)
    max_shot_ms: int | None = Field(default=None, ge=1000)
    group_lines_per_shot: int = Field(default=1, ge=1, le=10)
    beat_interval_ms: int = Field(default=2000, ge=100)
    snap_to_beat: bool = False

    @model_validator(mode="after")
    def check_bounds(self) -> TimelineConfig:
        if self.max_shot_ms is not None and self.max_shot_ms < self.min_shot_ms:
            raise ValueError("max_shot_ms 不能小于 min_shot_ms")
        return self


class RenderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(default=1080, ge=64, le=7680)
    height: int = Field(default=1920, ge=64, le=7680)
    fps: int = Field(default=30, ge=1, le=120)
    backend: Literal["svg", "canvas", "webgl", "pvk"] = "svg"
    font_family: str = "Noto Sans CJK SC, PingFang SC, Microsoft YaHei, sans-serif"
    fallback_fonts: tuple[str, ...] = ("DejaVu Sans", "sans-serif")
    background: str = "#0B1020"
    foreground: str = "#F5F7FA"
    accent: str = "#38BDF8"
    pixel_ratio: int = Field(default=1, ge=1, le=4)

    @property
    def aspect_ratio(self) -> str:
        from math import gcd

        g = gcd(self.width, self.height)
        return f"{self.width // g}:{self.height // g}"


class AudioConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tts_backend: Literal["silent", "edge", "volc"] = "edge"
    voice: str = "zh-CN-XiaoxiaoNeural"
    speed: float = Field(default=1.0, ge=0.5, le=2.5)
    sample_rate: int = Field(default=24000, ge=8000, le=96000)
    channels: int = Field(default=1, ge=1, le=8)
    tts_unit: Literal["block", "sentence", "act"] = "block"
    block_chars: int = Field(default=220, ge=20)
    inter_block_gap_ms: int = Field(default=120, ge=0, le=5000)
    bgm_path: str | None = None
    bgm_gain_db: float = Field(default=-18.0, ge=-60.0, le=12.0)
    target_lufs: float = Field(default=-16.0, ge=-40.0, le=-6.0)
    min_readable_ms_per_char: float = Field(default=55.0, ge=10.0)


class ComposeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container: Literal["mp4", "mkv", "webm"] = "mp4"
    # libx264 is the only H.264 encoder present in stock ffmpeg builds
    # (Ubuntu/Debian/Fedora packages and the common static builds). libopenh264
    # is Cisco's OpenH264 and has to be downloaded separately, and h264_nvenc
    # needs an NVIDIA GPU, so neither is a safe default: selecting them fails
    # with "Error selecting an encoder / Encoder not found".
    video_codec: Literal["libx264", "libopenh264", "libx265", "h264_nvenc"] = "libx264"
    audio_codec: Literal["aac", "libopus", "none"] = "aac"
    crf: int = Field(default=18, ge=0, le=51)
    preset: Literal["ultrafast", "veryfast", "faster", "fast", "medium", "slow"] = "fast"
    pix_fmt: str = "yuv420p"
    movflags: str = "+faststart"
    max_black_frame_sec: float = Field(default=0.5, ge=0.0)
    min_audio_rms_db: float = Field(default=-55.0, le=0.0)
    max_duration_drift_ms: int = Field(default=250, ge=0)


class StorageConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    db_path: str = "work/avd.sqlite3"
    # Assets live outside the cache tree: clearing caches must never delete
    # an adopted snapshot or a registered stock file.
    asset_dir: str = "assets"
    snapshot_dir: str = "assets/snapshots"
    cache_dir: str = "work/cache"
    render_dir: str = "work/render"
    audio_dir: str = "work/audio"
    output_dir: str = "output"
    hash_algorithm: Literal["sha256", "blake2b"] = "sha256"
    wal_mode: bool = True


class SourcePolicyConfig(BaseModel):
    """Rules for the three peer shot sources."""

    model_config = ConfigDict(extra="forbid")

    default_source: ShotSource = "vector"
    allow_stock: bool = True
    allow_generated: bool = True
    require_snapshot_for_generated: bool = True
    require_checksum_for_stock: bool = True
    max_generated_retries: int = Field(default=2, ge=0, le=10)


class PVKConfig(BaseModel):
    """How AVD reuses procedural-video-kit as its rendering/audio kernel."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    root: str | None = None
    prefer_pvk_render: bool = False
    fallback_to_builtin: bool = True


class BackendConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["none", "ark", "openai_compatible"] = "none"
    api_base: str | None = None
    chat_model: str | None = None
    tts_model: str | None = None
    image_model: str | None = None
    video_model: str | None = None
    timeout_sec: float = Field(default=60.0, gt=0)
    max_retries: int = Field(default=3, ge=0)


class StyleConfig(BaseModel):
    """Which visual direction the project follows."""

    model_config = ConfigDict(extra="forbid")

    preset: str = "knowledge_dark"
    apply_palette: bool = True
    grain: bool = False


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config_version: int = CONFIG_VERSION
    name: str = Field(default="untitled", min_length=1, max_length=120)
    title: str = ""
    preset: str = "knowledge_portrait"
    timeline: TimelineConfig = Field(default_factory=TimelineConfig)
    render: RenderConfig = Field(default_factory=RenderConfig)
    audio: AudioConfig = Field(default_factory=AudioConfig)
    compose: ComposeConfig = Field(default_factory=ComposeConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    sources: SourcePolicyConfig = Field(default_factory=SourcePolicyConfig)
    pvk: PVKConfig = Field(default_factory=PVKConfig)
    backends: BackendConfig = Field(default_factory=BackendConfig)
    style: StyleConfig = Field(default_factory=StyleConfig)
    tags: dict[str, Any] = Field(default_factory=dict)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, raw: str) -> ProjectConfig:
        return cls.model_validate_json(raw)


SECTIONS = ("timeline", "render", "audio", "compose", "storage", "sources", "pvk", "backends", "style")


def load_config(path: str | Path, *, env_prefix: str = "AVD_") -> ProjectConfig:
    """Load project config from JSON with flat environment overrides."""
    data: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    if "config_version" in data and data["config_version"] < CONFIG_VERSION:
        from avd.config.migrate import migrate_config

        data = migrate_config(data)
    cfg = ProjectConfig.model_validate(data)

    for section_name in SECTIONS:
        section = getattr(cfg, section_name)
        for field_name in type(section).model_fields:
            env_key = f"{env_prefix}{section_name.upper()}_{field_name.upper()}"
            if env_key not in os.environ:
                continue
            raw = os.environ[env_key]
            current = getattr(section, field_name)
            if isinstance(current, bool):
                value: Any = raw.strip().lower() in ("1", "true", "yes", "on")
            elif isinstance(current, int):
                value = int(raw)
            elif isinstance(current, float):
                value = float(raw)
            elif isinstance(current, (tuple, list)):
                value = [float(p) for p in raw.split(",") if p.strip()]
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
