"""TTS backend protocol, block synthesis API and the offline silent backend."""

from __future__ import annotations

import math
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from avd.config.models import AudioConfig
from avd.domain.scene import NarrationLine


@dataclass(frozen=True)
class TTSSegment:
    id: str
    text: str
    start_ms: int
    end_ms: int
    audio_path: Path | None = None
    word_cues: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class AudioSegment:
    path: Path
    duration_ms: int
    sample_rate: int
    channels: int


class TTSBackend(Protocol):
    name: str

    def synthesize_block(self, text: str, target: Path, cfg: AudioConfig) -> list[TTSSegment]:
        """Synthesize one block of text into ``target`` and return its cues."""

    def synthesize(self, lines: list[NarrationLine], out_dir: Path, cfg: AudioConfig) -> list[TTSSegment]:
        """Synthesize each narration line separately."""


class SilentTTSBackend:
    """Offline / CI backend: produces exact-duration silent PCM WAV files.

    It emits one cue per line so downstream alignment logic behaves the same
    way as with a real backend.
    """

    name = "silent"

    def synthesize_block(self, text: str, target: Path, cfg: AudioConfig) -> list[TTSSegment]:
        target.parent.mkdir(parents=True, exist_ok=True)
        duration_ms = max(1, round(len(text) * 180))
        _write_silence_wav(target, duration_ms, cfg.sample_rate, cfg.channels)
        return [
            TTSSegment(
                id=target.stem,
                text=text,
                start_ms=0,
                end_ms=duration_ms,
                audio_path=target,
                word_cues=[{"text": text, "start_ms": 0, "end_ms": duration_ms}],
            )
        ]

    def synthesize(self, lines: list[NarrationLine], out_dir: Path, cfg: AudioConfig) -> list[TTSSegment]:
        out_dir.mkdir(parents=True, exist_ok=True)
        result: list[TTSSegment] = []
        for line in sorted(lines, key=lambda l: (l.start_ms, l.id)):
            duration_ms = max(1, line.end_ms - line.start_ms)
            path = out_dir / f"{line.id}.wav"
            _write_silence_wav(path, duration_ms, cfg.sample_rate, cfg.channels)
            result.append(
                TTSSegment(
                    id=line.id,
                    text=line.text,
                    start_ms=line.start_ms,
                    end_ms=line.end_ms,
                    audio_path=path,
                    word_cues=[{"text": line.text, "start_ms": 0, "end_ms": duration_ms}],
                )
            )
        return result


def _write_silence_wav(path: Path, duration_ms: int, sample_rate: int, channels: int) -> None:
    frames = max(1, math.ceil(duration_ms * sample_rate / 1000))
    pcm = b"\x00\x00" * frames * channels
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)


def _edge_backend() -> TTSBackend:
    """Lazily load optional edge-tts backend."""
    from avd.audio.edge import EdgeTTSBackend

    return EdgeTTSBackend()


def _volc_backend() -> TTSBackend:
    from avd.audio.volc import VolcTTSBackend

    return VolcTTSBackend()


def get_backend(name: str) -> TTSBackend:
    if name == "silent":
        return SilentTTSBackend()
    if name == "edge":
        return _edge_backend()
    if name == "volc":
        return _volc_backend()
    raise KeyError(f"未知 TTS 后端: {name!r}")


def synthesize(lines: list[NarrationLine], out_dir: Path, cfg: AudioConfig) -> list[TTSSegment]:
    return get_backend(cfg.tts_backend).synthesize(lines, out_dir, cfg)
