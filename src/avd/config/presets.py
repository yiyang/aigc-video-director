"""Built-in presets for one creator's typical knowledge-video formats."""

from __future__ import annotations

from avd.config.models import AudioConfig, ComposeConfig, ProjectConfig, RenderConfig, TimelineConfig

PRESETS: dict[str, dict] = {
    "knowledge_portrait": {
        "render": {"width": 1080, "height": 1920, "fps": 30},
        "audio": {"tts_backend": "edge", "voice": "zh-CN-XiaoxiaoNeural", "speed": 1.08},
        "timeline": {"voice_first": True, "shot_padding_ms": 120},
    },
    "knowledge_landscape": {
        "render": {"width": 1920, "height": 1080, "fps": 30},
        "audio": {"tts_backend": "edge", "voice": "zh-CN-YunxiNeural", "speed": 1.05},
        "timeline": {"voice_first": True, "shot_padding_ms": 150, "group_lines_per_shot": 2},
    },
    "draft_fast": {
        "render": {"width": 540, "height": 960, "fps": 15},
        "audio": {"tts_backend": "silent"},
        "compose": {"preset": "ultrafast", "crf": 28, "audio_codec": "none"},
    },
}


def get_preset(name: str, project_name: str = "untitled") -> ProjectConfig:
    if name not in PRESETS:
        raise KeyError(f"未知预设 {name!r}，可选: {', '.join(PRESETS)}")
    spec = PRESETS[name]
    return ProjectConfig(
        name=project_name,
        preset=name,
        render=RenderConfig(**spec.get("render", {})),
        audio=AudioConfig(**spec.get("audio", {})),
        timeline=TimelineConfig(**spec.get("timeline", {})),
        compose=ComposeConfig(**spec.get("compose", {})),
    )
