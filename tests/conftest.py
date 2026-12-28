"""共享测试夹具：全部离线，临时目录隔离。"""

from __future__ import annotations

import pytest

from aigc_director.domain.enums import RhythmStyle
from aigc_director.domain.models import StoryInput
from aigc_director.settings import Settings


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        output_dir=tmp_path / "outputs",
        target_duration_sec=30,
        tolerance_sec=2,
        segment_duration_options=(4, 5),
        min_segment_sec=4,
        max_segments=10,
        fps=24,
    )


@pytest.fixture
def story() -> StoryInput:
    return StoryInput(
        theme="古镜之门",
        summary="探险家在旧书馆发现一面古镜。",
        script_prompt=(
            "雨夜的旧书馆里，艾琳翻开一面蒙尘的古镜。"
            "镜中映出的不是她的倒影，而是一双沉睡百年的眼睛。"
            "烛火骤暗，镜面裂开一道细缝。"
            "她把掌心贴上裂纹，唤出了镜后的名字。"
        ),
        style="dark",
        rhythm_style=RhythmStyle.MANJU,
        target_duration_sec=20,
        tolerance_sec=2,
        max_segments=5,
    )
