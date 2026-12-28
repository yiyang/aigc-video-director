"""FFmpeg 真实合成测试（小分辨率、短时长，离线可跑）。"""

import pytest

from aigc_director.domain.errors import RenderError
from aigc_director.render.ffmpeg import (
    concat_segments,
    duration_sec,
    extract_last_frame,
    ffmpeg_available,
    make_clip_from_frame,
)
from aigc_director.render.vector import VectorFrameRenderer
from aigc_director.script.styles import get_style

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="环境缺少 ffmpeg/ffprobe")


@pytest.fixture
def frame(tmp_path):
    from aigc_director.domain.enums import ShotKind
    from aigc_director.domain.models import Shot

    shot = Shot(number=1, title="t", golden_hook="h", visual_prompt="画面，无文字", kind=ShotKind.ESTABLISHING)
    return VectorFrameRenderer(160, 90).render(shot, get_style("cinematic"), tmp_path / "f.png").path


def test_make_probe_concat_and_tailframe(tmp_path, frame):
    c1 = make_clip_from_frame(frame, 1.0, tmp_path / "c1.mp4", fps=12)
    c2 = make_clip_from_frame(frame, 2.0, tmp_path / "c2.mp4", fps=12)
    assert abs(duration_sec(c1) - 1.0) < 0.2
    merged = concat_segments([c1, c2], tmp_path / "merged.mp4", fps=12, force_no_audio=True)
    assert abs(duration_sec(merged) - 3.0) < 0.3
    tail = extract_last_frame(merged, tmp_path / "tail.png")
    assert tail.exists() and tail.stat().st_size > 100


def test_missing_frame_raises(tmp_path):
    with pytest.raises(RenderError):
        make_clip_from_frame(tmp_path / "missing.png", 1.0, tmp_path / "out.mp4")
