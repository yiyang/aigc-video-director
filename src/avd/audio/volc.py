"""Optional Volcengine Seed TTS backend with word-level alignment."""

from __future__ import annotations

import base64
from pathlib import Path

import httpx

from avd.audio.tts import TTSSegment
from avd.config.models import AudioConfig
from avd.config.secrets import SecretStore
from avd.domain.scene import NarrationLine

VOLC_TTS_ENDPOINT = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"


class VolcTTSBackend:
    name = "volc"

    def __init__(self, secrets: SecretStore | None = None) -> None:
        self.secrets = secrets or SecretStore()

    def synthesize_block(self, text: str, target: Path, cfg: AudioConfig) -> list[TTSSegment]:
        token = self.secrets.require("volc_tts_token", "AVD_VOLC_TTS_TOKEN")
        app_key = self.secrets.get("volc_tts_app_key", "AVD_VOLC_TTS_APP_KEY")
        target.parent.mkdir(parents=True, exist_ok=True)
        headers = {"Authorization": f"Bearer;{token}", "X-Api-App-Key": app_key or ""}
        payload = {
            "app": {"appid": self.secrets.get("volc_app_id", "AVD_VOLC_APP_ID") or ""},
            "user": {"uid": "avd"},
            "audio": {
                "voice_type": cfg.voice,
                "encoding": "mp3",
                "speed_ratio": cfg.speed,
                "rate": cfg.sample_rate,
                "enable_emotion": True,
            },
            "request": {"reqid": target.stem, "text": text, "operation": "query"},
        }
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(VOLC_TTS_ENDPOINT, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
        audio_b64 = body.get("data")
        if not audio_b64:
            raise RuntimeError(f"火山 TTS 返回缺少音频数据: {target.stem}")
        target.write_bytes(base64.b64decode(audio_b64))
        cues = [
            {
                "text": group.get("text", ""),
                "start_ms": round(float(group.get("start", 0))),
                "end_ms": round(float(group.get("end", 0))),
            }
            for group in body.get("groups", [])
        ]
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
        token = self.secrets.require("volc_tts_token", "AVD_VOLC_TTS_TOKEN")
        app_key = self.secrets.get("volc_tts_app_key", "AVD_VOLC_TTS_APP_KEY")
        out_dir.mkdir(parents=True, exist_ok=True)
        results: list[TTSSegment] = []
        headers = {"Authorization": f"Bearer;{token}", "X-Api-App-Key": app_key or ""}
        with httpx.Client(timeout=60.0) as client:
            for line in sorted(lines, key=lambda l: (l.start_ms, l.id)):
                payload = {
                    "app": {"appid": self.secrets.get("volc_app_id", "AVD_VOLC_APP_ID") or ""},
                    "user": {"uid": "avd"},
                    "audio": {
                        "voice_type": cfg.voice,
                        "encoding": "mp3",
                        "speed_ratio": cfg.speed,
                        "rate": cfg.sample_rate,
                        "enable_emotion": True,
                    },
                    "request": {"reqid": line.id, "text": line.text, "operation": "query"},
                }
                resp = client.post(VOLC_TTS_ENDPOINT, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
                audio_b64 = body.get("data")
                if not audio_b64:
                    raise RuntimeError(f"火山 TTS 返回缺少音频数据: {line.id}")
                path = out_dir / f"{line.id}.mp3"
                path.write_bytes(base64.b64decode(audio_b64))
                cues = []
                for group in body.get("groups", []):
                    cues.append(
                        {
                            "text": group.get("text", ""),
                            "start_ms": round(float(group.get("start", 0))),
                            "end_ms": round(float(group.get("end", 0))),
                        }
                    )
                results.append(
                    TTSSegment(
                        id=line.id,
                        text=line.text,
                        start_ms=line.start_ms,
                        end_ms=line.end_ms,
                        audio_path=path,
                        word_cues=cues,
                    )
                )
        return results
