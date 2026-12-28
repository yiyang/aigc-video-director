"""Configuration, presets and migration tests."""

from avd.config.migrate import migrate_config
from avd.config.models import CONFIG_VERSION, ProjectConfig, load_config, save_config
from avd.config.presets import PRESETS, get_preset


def test_presets_are_valid():
    for name in PRESETS:
        cfg = get_preset(name, f"proj_{name}")
        assert cfg.name == f"proj_{name}"
        assert cfg.config_version == CONFIG_VERSION
        assert cfg.timeline.voice_first is True


def test_no_legacy_duration_constraints():
    cfg = ProjectConfig()
    assert not hasattr(cfg, "scheduling")
    assert cfg.timeline.min_shot_ms == 700
    assert cfg.timeline.max_shot_ms is None


def test_config_roundtrip_and_env_override(tmp_path, monkeypatch):
    cfg = get_preset("knowledge_portrait", "demo")
    path = save_config(cfg, tmp_path / "config.json")
    monkeypatch.setenv("AVD_RENDER_WIDTH", "720")
    monkeypatch.setenv("AVD_AUDIO_TTS_BACKEND", "silent")
    loaded = load_config(path)
    assert loaded.render.width == 720
    assert loaded.audio.tts_backend == "silent"
    assert loaded.name == "demo"


def test_migrate_legacy_v1():
    legacy = {
        "VIDEO_CONFIG": {
            "target_total_duration": 30,
            "segment_duration_options": [4, 5],
            "max_segments": 10,
            "force_no_audio": True,
        },
        "VOLC_CONFIG": {"api_key": "secret", "chat_model": "doubao"},
        "NGINX_CONFIG": {"local_image_dir": "/var/www/html/frames"},
    }
    migrated = migrate_config(legacy)
    cfg = ProjectConfig.model_validate(migrated)
    assert cfg.config_version == CONFIG_VERSION
    assert cfg.compose.audio_codec == "none"
    assert cfg.backends.provider == "ark"
    assert cfg.tags["legacy_nginx_image_dir"] == "/var/www/html/frames"
