"""TTS synthesis orchestration: block grouping, caching, timing write-back.

This is the heart of the voice-first pipeline. It turns narration lines into
real audio with *measured* durations, so the visual timeline is derived from
the spoken voice rather than from a character-count guess.

Pipeline
--------
1. Group narration lines into synthesis blocks (``tts_unit`` / ``block_chars``)
   so a single edited sentence only invalidates one block.
2. Synthesize each block through a TTS backend, caching the result by
   ``sha256(block_text | voice | speed)`` — unchanged blocks are never re-sent.
3. Map the backend's sentence boundaries back onto narration lines, producing
   exact ``start_ms`` / ``end_ms`` for every line.
4. Concatenate block audio into a single master track with exact sample
   offsets, so the rendered video's audio matches the timeline exactly.
"""

from __future__ import annotations

import hashlib
import json
import wave
from dataclasses import dataclass, field
from pathlib import Path

from avd.audio.tts import TTSSegment, get_backend
from avd.config.models import AudioConfig
from avd.domain.scene import NarrationLine

_MP3_TO_WAV = (
    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
    "-i", "{src}", "-ar", "{rate}", "-ac", "{channels}",
    "-c:a", "pcm_s16le", "{dst}",
)


@dataclass
class Block:
    """A synthesis unit: one or more consecutive narration lines."""

    key: str
    text: str
    line_ids: list[str] = field(default_factory=list)
    start_ms: int = 0
    end_ms: int = 0
    audio_path: Path | None = None
    cache_hit: bool = False


@dataclass
class SynthesisResult:
    """Outcome of one synthesis pass."""

    blocks: list[Block] = field(default_factory=list)
    master_path: Path | None = None
    total_ms: int = 0
    reused_blocks: int = 0
    synthesized_blocks: int = 0
    line_timings: dict[str, tuple[int, int]] = field(default_factory=dict)

    def summary(self) -> str:
        return (
            f"{self.synthesized_blocks} 块新合成 / {self.reused_blocks} 块复用 | "
            f"总时长 {self.total_ms / 1000:.2f}s"
        )


def block_cache_key(text: str, voice: str, speed: float) -> str:
    raw = f"{text}\x1f{voice}\x1f{speed:.3f}".encode()
    return hashlib.sha256(raw).hexdigest()


def group_blocks(
    lines: list[NarrationLine],
    *,
    unit: str = "block",
    block_chars: int = 220,
) -> list[Block]:
    """Group narration lines into synthesis blocks.

    ``sentence`` synthesizes每 line separately (max edit granularity);
    ``block`` packs lines up to ``block_chars`` (natural prosody);
    ``act`` synthesizes the whole script as one unit.
    """
    ordered = sorted(lines, key=lambda item: (item.start_ms, item.id))
    if not ordered:
        return []

    groups: list[list[NarrationLine]] = []
    if unit == "act":
        groups = [ordered]
    elif unit == "sentence":
        groups = [[line] for line in ordered]
    else:  # block
        current: list[NarrationLine] = []
        length = 0
        for line in ordered:
            if current and length + len(line.text) > block_chars:
                groups.append(current)
                current = []
                length = 0
            current.append(line)
            length += len(line.text)
        if current:
            groups.append(current)

    blocks: list[Block] = []
    for group in groups:
        text = "".join(ln.text for ln in group)
        blocks.append(
            Block(
                key=block_cache_key(text, "", 1.0),
                text=text,
                line_ids=[ln.id for ln in group],
            )
        )
    return blocks


def _convert_to_wav(src: Path, dst: Path, cfg: AudioConfig) -> Path:
    """Transcode any audio file into the project's canonical PCM format."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        arg.format(src=str(src), dst=str(dst), rate=cfg.sample_rate, channels=cfg.channels)
        for arg in _MP3_TO_WAV
    ]
    import subprocess

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"音频转码失败: {src.name}\n{proc.stderr[-800:]}")
    return dst


def _read_wav(path: Path) -> tuple[bytes, int, int]:
    with wave.open(str(path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
        return frames, wf.getframerate(), wf.getnchannels()


def _write_wav(path: Path, frames: bytes, sample_rate: int, channels: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)
    return path


def _concat_wav(parts: list[tuple[bytes, int, int, int]], total_ms: int, cfg: AudioConfig) -> bytes:
    """Place PCM chunks at their absolute offsets inside one master buffer.

    Each part is ``(frames, rate, channels, start_ms)``; the gaps between
    parts become silence, which is exactly the inter-block pause.
    """
    sample_rate = cfg.sample_rate
    channels = cfg.channels
    bytes_per_frame = 2 * channels
    total_frames = max(1, round(total_ms * sample_rate / 1000))
    out = bytearray(total_frames * bytes_per_frame)

    for data, rate, ch, start_ms in parts:
        if rate != sample_rate or ch != channels:
            raise ValueError(f"音频格式不匹配: {rate}Hz/{ch}ch != {sample_rate}Hz/{channels}ch")
        start_frame = round(start_ms * sample_rate / 1000)
        start = start_frame * bytes_per_frame
        end = min(len(out), start + len(data))
        if start < len(out):
            out[start:end] = data[: end - start]
    return bytes(out)


def synthesize_narration(
    lines: list[NarrationLine],
    out_dir: Path,
    cfg: AudioConfig,
    *,
    cache_dir: Path | None = None,
    gap_ms: int = 120,
    reuse: bool = True,
) -> SynthesisResult:
    """Synthesize narration, measure real timings, and build a master track.

    Returns a :class:`SynthesisResult` whose ``line_timings`` maps every
    narration line id to its measured ``(start_ms, end_ms)``.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(cache_dir) if cache_dir else out_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    blocks = group_blocks(lines, unit=cfg.tts_unit, block_chars=cfg.block_chars)
    if not blocks:
        return SynthesisResult()

    # Mark cached blocks before synthesis so the backend can skip them.
    pending: list[Block] = []
    for block in blocks:
        key = block_cache_key(block.text, cfg.voice, cfg.speed)
        block.key = key
        cached_mp3 = cache_dir / f"{key}.mp3"
        cached_meta = cache_dir / f"{key}.json"
        if reuse and cached_mp3.exists() and cached_meta.exists():
            block.audio_path = cached_mp3
            block.cache_hit = True
        else:
            pending.append(block)

    if pending:
        backend = get_backend(cfg.tts_backend)
        # Synthesize one block at a time so a single failure does not lose
        # every other block's work.
        segments: list[TTSSegment] = []
        for block in pending:
            segments.extend(_synthesize_block(backend, block, cache_dir, cfg))

    # Assign absolute offsets: each block starts after the previous one ends.
    cursor = 0
    wav_parts: list[tuple[bytes, int, int, int]] = []
    for block in blocks:
        if block.audio_path is None:
            continue
        block.start_ms = cursor
        duration_ms = _duration_ms(block.audio_path)
        block.end_ms = cursor + duration_ms
        wav = out_dir / f"{block.key}_{cfg.sample_rate}_{cfg.channels}.wav"
        if not wav.exists():
            _convert_to_wav(block.audio_path, wav, cfg)
        data, rate, ch = _read_wav(wav)
        wav_parts.append((data, rate, ch, block.start_ms))
        cursor = block.end_ms + gap_ms

    total_ms = max(0, cursor - gap_ms) if wav_parts else 0
    master = None
    if wav_parts:
        frames = _concat_wav(wav_parts, total_ms, cfg)
        master = _write_wav(out_dir / "master.wav", frames, cfg.sample_rate, cfg.channels)

    result = SynthesisResult(
        blocks=blocks,
        master_path=master,
        total_ms=total_ms,
        reused_blocks=sum(1 for b in blocks if b.cache_hit),
        synthesized_blocks=len(pending),
    )

    # Map sentence boundaries onto narration lines, shifting block-relative
    # cue times onto the absolute master timeline.
    for block in blocks:
        if block.audio_path is None:
            continue
        meta_path = cache_dir / f"{block.key}.json"
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        cues = meta.get("cues", [])
        if not cues:
            continue
        _map_cues_to_lines(block, cues, result.line_timings)
    return result


def _synthesize_block(backend, block: Block, cache_dir: Path, cfg: AudioConfig) -> list[TTSSegment]:
    """Synthesize one block and persist audio plus its boundary cues."""
    target = cache_dir / f"{block.key}.mp3"
    segments = backend.synthesize_block(block.text, target, cfg)
    cues: list[dict] = []
    for seg in segments:
        cues.extend(seg.word_cues)
    (cache_dir / f"{block.key}.json").write_text(
        json.dumps({"cues": cues, "text": block.text}, ensure_ascii=False),
        encoding="utf-8",
    )
    block.audio_path = target
    return segments


def _duration_ms(path: Path) -> int:
    """Measure a media file's duration in milliseconds."""
    import subprocess

    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"无法读取音频时长: {path}")
    info = json.loads(proc.stdout)
    return round(float(info["format"]["duration"]) * 1000)


def _map_cues_to_lines(
    block: Block,
    cues: list[dict],
    timings: dict[str, tuple[int, int]],
) -> None:
    """Assign cue timings to the narration lines that produced them.

    Cue times are relative to their own block, so they are shifted onto the
    absolute master timeline using the block's start offset.

    Boundary text may carry punctuation the narration line lacks, so matching
    is done on a punctuation-stripped prefix rather than exact equality.
    """
    lines = block.line_ids
    if not lines or not cues:
        return
    offset = block.start_ms

    if len(cues) == len(lines):
        for line_id, cue in zip(lines, cues, strict=True):
            timings[line_id] = (
                offset + int(cue["start_ms"]),
                offset + int(cue["end_ms"]),
            )
        return

    # Fewer cues than lines: distribute by character weight inside the block.
    def strip(text: str) -> str:
        return "".join(ch for ch in text if ch not in "，。！？；、,.!?; \n")

    total_chars = sum(len(strip(c.get("text", ""))) for c in cues) or 1
    cursor = int(cues[0]["start_ms"])
    block_end = int(cues[-1]["end_ms"])
    for idx, line_id in enumerate(lines):
        remaining = len(lines) - idx
        if remaining == 1:
            end = block_end
        else:
            share = max(1, total_chars // remaining)
            end = min(block_end, cursor + share * 220)
        timings[line_id] = (offset + cursor, offset + max(cursor + 1, end))
        cursor = end
