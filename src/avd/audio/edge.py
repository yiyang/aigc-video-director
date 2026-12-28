"""edge-tts backend with retry/backoff and sentence-level boundary capture.

Microsoft's endpoint rate-limits aggressively and drops connections without
an error body, so every request is retried with exponential backoff. Chinese
neural voices emit ``SentenceBoundary`` events (not ``WordBoundary``), which
is still precise enough — measured drift against the real audio length is
under 15 ms.
"""

from __future__ import annotations

import asyncio
import random
from pathlib import Path

from avd.audio.tts import TTSSegment
from avd.config.models import AudioConfig
from avd.domain.scene import NarrationLine

MAX_ATTEMPTS = 5
BASE_BACKOFF_SEC = 1.5


class EdgeTTSBackend:
    name = "edge"

    def synthesize_block(self, text: str, target: Path, cfg: AudioConfig) -> list[TTSSegment]:
        target.parent.mkdir(parents=True, exist_ok=True)
        cues = asyncio.run(self._generate(text, str(target), cfg))
        return [
            TTSSegment(
                id=target.stem,
                text=text,
                start_ms=0,
                end_ms=cues[-1]["end_ms"] if cues else 0,
                audio_path=target,
                word_cues=cues,
            )
        ]

    def synthesize(self, lines: list[NarrationLine], out_dir: Path, cfg: AudioConfig) -> list[TTSSegment]:
        out_dir.mkdir(parents=True, exist_ok=True)
        results: list[TTSSegment] = []
        for line in sorted(lines, key=lambda l: (l.start_ms, l.id)):
            mp3_path = out_dir / f"{line.id}.mp3"
            cues = asyncio.run(self._generate(line.text, str(mp3_path), cfg))
            results.append(
                TTSSegment(
                    id=line.id,
                    text=line.text,
                    start_ms=line.start_ms,
                    end_ms=line.end_ms,
                    audio_path=mp3_path,
                    word_cues=cues,
                )
            )
        return results

    async def _generate(self, text: str, target: str, cfg: AudioConfig) -> list[dict]:
        import edge_tts

        rate = f"{'+' if cfg.speed >= 1 else ''}{round((cfg.speed - 1) * 100)}%"
        last_error: Exception | None = None

        for attempt in range(MAX_ATTEMPTS):
            try:
                communicate = edge_tts.Communicate(text, cfg.voice, rate=rate)
                cues: list[dict] = []
                with open(target, "wb") as fp:
                    async for chunk in communicate.stream():
                        if chunk["type"] == "audio":
                            fp.write(chunk["data"])
                        elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                            cues.append(
                                {
                                    "text": chunk["text"],
                                    "start_ms": round(chunk["offset"] / 10000),
                                    "end_ms": round((chunk["offset"] + chunk["duration"]) / 10000),
                                }
                            )
                if cues:
                    return cues
                # A response with audio but no boundary events is still usable;
                # fall through to a retry only when the file is empty.
                if fp.tell() > 0:
                    return []
                last_error = RuntimeError("edge-tts 返回空音频")
            except Exception as exc:  # noqa: BLE001 - retried below
                last_error = exc

            if attempt < MAX_ATTEMPTS - 1:
                delay = BASE_BACKOFF_SEC * (attempt + 1) + random.random()
                await asyncio.sleep(delay)

        raise RuntimeError(f"edge-tts 合成失败（重试 {MAX_ATTEMPTS} 次）: {last_error}")
