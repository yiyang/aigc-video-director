"""FFmpeg / ffprobe 封装：片段生成、拼接、字幕烧录、尾帧提取。"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from aigc_director.domain.errors import RenderError


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


_ENCODER_CHOICES = ("libx264", "libopenh264", "mpeg4")
_encoder_cache: str | None = None


def video_encoder() -> str:
    """按本机 FFmpeg 能力自动选择 H.264 编码器，缺省回退 MPEG-4。"""
    global _encoder_cache
    if _encoder_cache is not None:
        return _encoder_cache
    result = _run(["ffmpeg", "-hide_banner", "-encoders"])
    available = result.stdout
    for candidate in _ENCODER_CHOICES:
        if candidate in available:
            _encoder_cache = candidate
            return candidate
    raise RenderError("FFmpeg 未提供任何可用视频编码器")


def _encoder_args(bitrate: str = "2500k") -> list[str]:
    encoder = video_encoder()
    if encoder == "libx264":
        return ["-c:v", encoder, "-preset", "veryfast", "-crf", "20"]
    if encoder == "libopenh264":
        return ["-c:v", encoder, "-b:v", bitrate]
    return ["-c:v", encoder, "-q:v", "5"]


def _run(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RenderError(f"FFmpeg 执行失败: {type(exc).__name__}: {exc}") from exc


def probe(path: str | Path) -> dict[str, object]:
    file = Path(path)
    if not file.exists():
        raise RenderError(f"文件不存在: {file}")
    result = _run([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(file),
    ])
    if result.returncode != 0:
        raise RenderError(f"ffprobe 失败: {result.stderr.strip()[:300]}")
    try:
        return json.loads(result.stdout)  # type: ignore[no-any-return]
    except json.JSONDecodeError as exc:
        raise RenderError("ffprobe 输出不是合法 JSON") from exc


def duration_sec(path: str | Path) -> float:
    data = probe(path)
    fmt = data.get("format", {})
    assert isinstance(fmt, dict)
    return float(fmt.get("duration", 0.0))


def make_clip_from_frame(
    frame_path: str | Path,
    duration: float,
    output_path: str | Path,
    fps: int = 24,
) -> Path:
    """将单张静态帧编码成指定时长的 MP4 片段（纯代码视频生成路径）。"""
    if not ffmpeg_available():
        raise RenderError("未检测到 ffmpeg/ffprobe，无法合成视频")
    frame, out = Path(frame_path), Path(output_path)
    if not frame.exists():
        raise RenderError(f"帧文件不存在: {frame}")
    if duration <= 0:
        raise RenderError("片段时长必须 > 0")
    out.parent.mkdir(parents=True, exist_ok=True)
    result = _run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-loop", "1", "-framerate", str(fps), "-i", str(frame),
        "-t", f"{duration:.3f}",
        *_encoder_args(),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-an", str(out),
    ])
    if result.returncode != 0 or not out.exists():
        raise RenderError(f"片段编码失败: {result.stderr.strip()[:300]}")
    return out


def concat_segments(
    segment_paths: Sequence[str | Path],
    output_path: str | Path,
    fps: int = 24,
    force_no_audio: bool = False,
) -> Path:
    """按给定顺序拼接多个 MP4 片段并重新编码，保证时间轴精确、编码参数一致。"""
    if not segment_paths:
        raise RenderError("拼接列表为空")
    if not ffmpeg_available():
        raise RenderError("未检测到 ffmpeg/ffprobe，无法拼接视频")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="director-concat-") as tmp:
        list_file = Path(tmp) / "segments.txt"
        lines = ["ffconcat version 1.0"]
        for p in segment_paths:
            path = Path(p).resolve()
            if not path.exists():
                raise RenderError(f"片段不存在: {path}")
            escaped = str(path).replace("'", "'\\''")
            lines.append(f"file '{escaped}'")
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-r", str(fps),
            *_encoder_args(),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        ]
        if force_no_audio:
            cmd.append("-an")
        else:
            cmd += ["-c:a", "aac", "-b:a", "128k"]
        cmd.append(str(out))
        result = _run(cmd)
        if result.returncode != 0 or not out.exists():
            raise RenderError(f"视频拼接失败: {result.stderr.strip()[:300]}")
    return out


def burn_subtitles(video_path: str | Path, srt_path: str | Path, output_path: str | Path) -> Path:
    """烧录 SRT 字幕；若当前 FFmpeg 缺少 libass，则复制原视频并抛出明确提示由调用方降级。"""
    video, srt, out = Path(video_path), Path(srt_path), Path(output_path)
    if not video.exists() or not srt.exists():
        raise RenderError("字幕烧录缺少输入视频或 SRT 文件")
    out.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(srt.resolve()).replace("\\", "/").replace(":", "\\:")
    result = _run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
        "-vf", f"subtitles=filename='{escaped}'",
        *_encoder_args(), "-pix_fmt", "yuv420p",
        "-c:a", "copy", str(out),
    ])
    if result.returncode != 0 or not out.exists():
        raise RenderError(f"字幕烧录失败（可能需要 libass）: {result.stderr.strip()[:300]}")
    return out


def extract_last_frame(video_path: str | Path, output_path: str | Path) -> Path:
    """提取尾帧，供尾帧续接转场复用。"""
    video, out = Path(video_path), Path(output_path)
    if not video.exists():
        raise RenderError(f"视频不存在: {video}")
    out.parent.mkdir(parents=True, exist_ok=True)
    result = _run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-sseof", "-0.1", "-i", str(video),
        "-frames:v", "1", "-update", "1", str(out),
    ])
    if result.returncode != 0 or not out.exists():
        raise RenderError(f"尾帧提取失败: {result.stderr.strip()[:300]}")
    return out
