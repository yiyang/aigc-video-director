"""配置校验与脱敏测试。"""

import pytest

from aigc_director.domain.enums import AspectRatio, RhythmStyle
from aigc_director.settings import Settings


def test_settings_env_defaults_applied(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DIRECTOR_STYLE", "dark")
    monkeypatch.setenv("DIRECTOR_RHYTHM", "movie")
    monkeypatch.setenv("DIRECTOR_ASPECT", "16:9")
    s = Settings.from_env(dotenv=False)
    assert s.default_style == "dark"
    assert s.default_rhythm is RhythmStyle.MOVIE
    assert s.default_aspect is AspectRatio.LANDSCAPE


def test_settings_redaction():
    s = Settings(ark_api_key="super-secret-value")
    redacted = s.redacted()
    assert "super-secret-value" not in str(redacted)
    assert redacted["ark_api_key_configured"] is True


def test_settings_validation():
    Settings().validate()
    with pytest.raises(ValueError):
        Settings(target_duration_sec=2, min_segment_sec=4).validate()
    with pytest.raises(ValueError):
        Settings(segment_duration_options=(2, 4), min_segment_sec=4).validate()
    with pytest.raises(ValueError):
        Settings(fps=0).validate()
