"""矢量帧渲染测试：确定性、画幅与镜头类型覆盖。"""

import pytest
from PIL import Image

from aigc_director.domain.enums import AspectRatio, ShotKind
from aigc_director.domain.errors import RenderError
from aigc_director.render.vector import DIMENSIONS, VectorFrameRenderer
from aigc_director.script.styles import get_style


@pytest.mark.parametrize("kind", list(ShotKind))
def test_render_each_shot_kind(tmp_path, kind):
    from aigc_director.domain.models import Shot

    shot = Shot(
        number=1, title="t", golden_hook="h", visual_prompt="画面，无文字",
        kind=kind, duration_sec=4,
    )
    asset = VectorFrameRenderer(160, 280).render(
        shot, get_style("dark"), tmp_path / f"{kind.value}.png",
        aspect=AspectRatio.VERTICAL, project_id="p",
    )
    assert asset.width == 160 and asset.height == 280
    assert asset.metadata["no_text"] is True
    with Image.open(asset.path) as im:
        assert im.size == (160, 280)


def test_render_is_deterministic(tmp_path):
    from aigc_director.domain.models import Shot

    shot = Shot(number=2, title="t", golden_hook="h", visual_prompt="画面，无文字")
    r = VectorFrameRenderer(120, 200)
    a = r.render(shot, get_style("scifi"), tmp_path / "a.png", project_id="p")
    b = r.render(shot, get_style("scifi"), tmp_path / "b.png", project_id="p")
    assert a.digest == b.digest


def test_default_dimensions():
    assert VectorFrameRenderer().dimensions(AspectRatio.LANDSCAPE) == DIMENSIONS[AspectRatio.LANDSCAPE]


def test_invalid_dimension_pair():
    with pytest.raises(RenderError):
        VectorFrameRenderer(width=100)
