"""配置校验与脱敏测试。"""

import pytest

from aigc_director.settings import Settings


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
