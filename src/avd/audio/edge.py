"""Optional edge-tts backend with WordBoundary alignment."""

from __future__ import annotations

import asyncio
from pathlib import Path

import edge_tts

from avd.audio.tts import TTSSegment
from avd.config.models import AudioConfig
from avd.domain.scene import NarrationLine


class EdgeTTSBackend:
    name = "edge"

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
        communicate = edge_tts.Communicate(text, cfg.voice, rate=f"+{round((cfg.speed - 1) * 100)}%")
        cues: list[dict] = []
        with open(target, "wb") as fp:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    fp.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    cues.append(
                        {
                            "text": chunk["text"],
                            "start_ms": round(chunk["offset"] / 10000),
                            "end_ms": round((chunk["offset"] + chunk["duration"]) / 10000),
                        }
                    )
        return cues
