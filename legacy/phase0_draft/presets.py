"""Built-in project presets."""

from __future__ import annotations

from avd.config.models import AudioConfig, ComposeConfig, ProjectConfig, RenderConfig, SchedulingConfig

PRESETS: dict[str, dict] = {
    "portrait_1080x1920": {
        "render": {"width": 1080, "height": 1920, "fps": 30},
        "audio": {"tts_backend": "edge"},
        "scheduling": {"target_total_sec": 30.0, "allowed_shot_sec": (4.0, 5.0)},
    },
    "landscape_1920x1080": {
        "render": {"width": 1920, "height": 1080, "fps": 30},
        "audio": {"tts_backend": "edge"},
        "scheduling": {"target_total_sec": 60.0, "allowed_shot_sec": (4.0, 5.0, 6.0)},
    },
    "square_1080x1080": {
        "render": {"width": 1080, "height": 1080, "fps": 30},
        "scheduling": {"target_total_sec": 30.0},
    },
    "legacy_30s_4x5": {
        "render": {"width": 1080, "height": 1920, "fps": 30, "background": "#000000"},
        "audio": {"tts_backend": "silent"},
        "scheduling": {
            "target_total_sec": 30.0,
            "tolerance_sec": 2.0,
            "min_shot_sec": 4.0,
            "allowed_shot_sec": (4.0, 5.0),
            "max_shots": 10,
        },
        "compose": {"audio_codec": "none"},
    },
    "ci_offline": {
        "render": {"width": 320, "height": 568, "fps": 12},
        "audio": {"tts_backend": "silent"},
        "compose": {"preset": "ultrafast", "crf": 28, "audio_codec": "none"},
        "scheduling": {"target_total_sec": 8.0, "max_shots": 2},
    },
}


def get_preset(name: str, project_name: str = "untitled") -> ProjectConfig:
    """Create a ProjectConfig seeded from a named preset."""
    if name not in PRESETS:
        raise KeyError(f"未知预设 {name!r}，可选: {', '.join(PRESETS)}")
    spec = PRESETS[name]
    return ProjectConfig(
        name=project_name,
        preset=name,
        render=RenderConfig(**spec.get("render", {})),
        audio=AudioConfig(**spec.get("audio", {})),
        scheduling=SchedulingConfig(**spec.get("scheduling", {})),
        compose=ComposeConfig(**spec.get("compose", {})),
    )
