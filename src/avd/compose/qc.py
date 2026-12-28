"""Media quality control using ffprobe and deterministic signal checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from avd.compose.pipeline import probe_media
from avd.config.models import ComposeConfig


@dataclass
class QCReport:
    ok: bool
    duration_sec: float = 0.0
    video_codec: str = ""
    audio_codec: str = ""
    width: int = 0
    height: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"QC {'PASS' if self.ok else 'FAIL'} | {self.width}x{self.height} "
            f"{self.duration_sec:.3f}s | v={self.video_codec} a={self.audio_codec or '-'} | "
            f"errors={len(self.errors)} warnings={len(self.warnings)}"
        )


def run_qc(
    path: Path,
    cfg: ComposeConfig,
    *,
    expected_duration_sec: float | None = None,
    expect_audio: bool | None = None,
) -> QCReport:
    """Inspect a finished media file and flag hard failures."""
    info = probe_media(path)
    fmt = info.get("format", {})
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(fmt.get("duration") or (video or {}).get("duration") or 0.0)
    errors: list[str] = []
    warnings: list[str] = []

    if video is None:
        errors.append("文件不含视频流")
    if duration <= 0:
        errors.append("视频时长为 0 或无法读取")
    if expected_duration_sec is not None and abs(duration - expected_duration_sec) > 0.25:
        errors.append(f"时长偏差过大: 期望 {expected_duration_sec:.3f}s，实际 {duration:.3f}s")

    want_audio = (cfg.audio_codec != "none") if expect_audio is None else expect_audio
    if want_audio and audio is None:
        errors.append("期望存在音轨但未找到")
    if not want_audio and audio is not None:
        warnings.append("存在未预期的音轨")

    return QCReport(
        ok=not errors,
        duration_sec=duration,
        video_codec=(video or {}).get("codec_name", ""),
        audio_codec=(audio or {}).get("codec_name", ""),
        width=int((video or {}).get("width", 0)),
        height=int((video or {}).get("height", 0)),
        errors=errors,
        warnings=warnings,
    )
