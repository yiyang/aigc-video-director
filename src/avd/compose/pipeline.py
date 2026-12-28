"""Deterministic SVG → PNG → ffmpeg MP4 composition."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from avd.config.models import AudioConfig, ComposeConfig, RenderConfig


class FFmpegError(RuntimeError):
    def __init__(self, cmd: list[str], stderr: str) -> None:
        self.cmd = cmd
        super().__init__(f"ffmpeg 执行失败: {' '.join(cmd[:6])} ...\n{stderr[-1500:]}")


def _run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise FFmpegError(cmd, proc.stderr)
    return proc.stderr


def rasterize_svg_sequence(svg_dir: Path, png_dir: Path, *, scale: float = 1.0) -> list[Path]:
    """Rasterize a directory of SVG frames into PNGs using cairosvg."""
    import cairosvg

    png_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for svg in sorted(svg_dir.glob("frame_*.svg")):
        out = png_dir / f"{svg.stem}.png"
        cairosvg.svg2png(url=str(svg), write_to=str(out), scale=scale)
        outputs.append(out)
    return outputs


def frames_to_png(svg_frames: list[Path], png_dir: Path, *, scale: float = 1.0) -> list[Path]:
    import cairosvg

    png_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for svg in svg_frames:
        out = png_dir / f"{svg.stem}.png"
        cairosvg.svg2png(url=str(svg), write_to=str(out), scale=scale)
        outputs.append(out)
    return outputs


def encode_frames(
    png_dir: Path,
    output: Path,
    *,
    fps: int,
    render: RenderConfig,
    compose: ComposeConfig,
    audio: AudioConfig,
    audio_track: Path | None = None,
    subtitle_path: Path | None = None,
) -> Path:
    """Encode numbered PNG frames into a final video."""
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(fps),
        "-i", str(png_dir / "frame_%06d.png"),
    ]
    if audio_track and audio_track.exists() and compose.audio_codec != "none":
        cmd += ["-i", str(audio_track)]
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        cmd += ["-map", "0:v:0"]

    cmd += ["-c:v", compose.video_codec]
    if compose.video_codec == "libopenh264":
        # OpenH264 uses bitrate rather than CRF; map CRF roughly to a target bitrate.
        bitrate_k = int(8000 * (0.85 ** compose.crf))
        cmd += ["-b:v", f"{max(300, bitrate_k)}k"]
    else:
        cmd += ["-crf", str(compose.crf), "-preset", compose.preset]
    cmd += ["-pix_fmt", compose.pix_fmt]
    if audio_track and audio_track.exists() and compose.audio_codec != "none":
        cmd += ["-c:a", compose.audio_codec, "-shortest"]
    else:
        cmd += ["-an"]

    if subtitle_path and subtitle_path.exists():
        cmd += ["-vf", f"subtitles={subtitle_path}"]

    cmd += ["-movflags", compose.movflags, str(output)]
    _run(cmd)
    return output


def probe_media(path: Path) -> dict:
    """Return ffprobe stream/format metadata as a dict."""
    cmd = [
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 失败: {proc.stderr[-800:]}")
    return json.loads(proc.stdout)
