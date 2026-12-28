"""视觉风格库测试。"""

import pytest
from pydantic import ValidationError

from aigc_director.domain.errors import ScriptError
from aigc_director.domain.models import VisualStyle
from aigc_director.script.styles import STYLES, get_style, list_styles


def test_all_legacy_styles_present():
    expected = {
        "cinematic", "realistic_photo", "shonen", "shoujo", "seinen", "dark",
        "scifi", "oil_painting", "watercolor", "cyberpunk_city",
        "street_photography", "studio_portrait",
    }
    assert expected <= set(STYLES)


def test_each_style_has_palette_and_no_text():
    for style in list_styles():
        assert len(style.palette) >= 3
        assert "无文字" in style.prompt
        assert style.key == get_style(style.key).key


def test_unknown_style():
    with pytest.raises(ScriptError):
        get_style("nonexistent")


def test_visual_style_rejects_text_prompt():
    with pytest.raises(ValidationError):
        VisualStyle(
            key="bad", name="bad", prompt="画面上有巨大标语", keywords=("x",),
            palette=("#000000", "#111111", "#222222"), accent="#333333",
        )
