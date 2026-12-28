"""强校验配置：密钥只来自环境变量 / .env，绝不落盘到产物。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from aigc_director.domain.enums import AspectRatio, RhythmStyle


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DIRECTOR_DATA_DIR", "./data")))
    output_dir: Path = field(default_factory=lambda: Path(os.getenv("DIRECTOR_OUTPUT_DIR", "./outputs")))
    ark_api_key: str = ""
    ark_api_base: str = "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
    ark_chat_model: str = "doubao-seed-1-6-251015"
    target_duration_sec: int = 30
    tolerance_sec: int = 2
    segment_duration_options: tuple[int, ...] = (4, 5)
    min_segment_sec: int = 4
    max_segments: int = 10
    default_style: str = "cinematic"
    default_rhythm: RhythmStyle = RhythmStyle.MANJU
    default_aspect: AspectRatio = AspectRatio.VERTICAL
    fps: int = 24
    force_no_audio: bool = False
    request_timeout_sec: float = 30.0

    @classmethod
    def from_env(cls, dotenv: bool = True) -> Settings:
        if dotenv:
            load_dotenv(override=False)
        raw_options = os.getenv("DIRECTOR_SEGMENT_OPTIONS", "4,5").split(",")
        options = tuple(sorted({int(x.strip()) for x in raw_options if x.strip()}))
        return cls(
            data_dir=Path(os.getenv("DIRECTOR_DATA_DIR", "./data")),
            output_dir=Path(os.getenv("DIRECTOR_OUTPUT_DIR", "./outputs")),
            ark_api_key=os.getenv("ARK_API_KEY", ""),
            ark_api_base=os.getenv(
                "ARK_API_BASE", "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
            ),
            ark_chat_model=os.getenv("ARK_CHAT_MODEL", "doubao-seed-1-6-251015"),
            target_duration_sec=int(os.getenv("DIRECTOR_TARGET_DURATION", "30")),
            tolerance_sec=int(os.getenv("DIRECTOR_TOLERANCE", "2")),
            segment_duration_options=options or (4, 5),
            min_segment_sec=int(os.getenv("DIRECTOR_MIN_SEGMENT", "4")),
            max_segments=int(os.getenv("DIRECTOR_MAX_SEGMENTS", "10")),
            default_style=os.getenv("DIRECTOR_STYLE", "cinematic"),
            default_rhythm=RhythmStyle(os.getenv("DIRECTOR_RHYTHM", "manju")),
            default_aspect=AspectRatio(os.getenv("DIRECTOR_ASPECT", "9:16")),
            fps=int(os.getenv("DIRECTOR_FPS", "24")),
            force_no_audio=os.getenv("DIRECTOR_FORCE_NO_AUDIO", "0") == "1",
        )

    def validate(self) -> None:
        if self.target_duration_sec < self.min_segment_sec:
            raise ValueError("目标总时长不得小于单镜最小时长")
        if not self.segment_duration_options or min(self.segment_duration_options) < self.min_segment_sec:
            raise ValueError("单镜时长选项不得低于 min_segment_sec")
        if self.max_segments < 1:
            raise ValueError("max_segments 必须 >= 1")
        if self.fps < 1 or self.fps > 120:
            raise ValueError("fps 必须在 1..120")
        if self.default_rhythm not in RhythmStyle or self.default_aspect not in AspectRatio:
            raise ValueError("默认节奏或画幅非法")

    def redacted(self) -> dict[str, object]:
        return {
            "data_dir": str(self.data_dir),
            "output_dir": str(self.output_dir),
            "ark_api_key_configured": bool(self.ark_api_key),
            "ark_api_base": self.ark_api_base,
            "ark_chat_model": self.ark_chat_model,
            "target_duration_sec": self.target_duration_sec,
            "segment_duration_options": list(self.segment_duration_options),
            "max_segments": self.max_segments,
            "fps": self.fps,
        }
