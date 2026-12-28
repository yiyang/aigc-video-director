"""纯代码矢量帧渲染与 FFmpeg 合成。"""

from aigc_director.render.ffmpeg import (
    burn_subtitles,
    concat_segments,
    extract_last_frame,
    ffmpeg_available,
    make_clip_from_frame,
    probe,
)
from aigc_director.render.vector import VectorFrameRenderer

__all__ = [
    "VectorFrameRenderer",
    "ffmpeg_available",
    "probe",
    "make_clip_from_frame",
    "concat_segments",
    "burn_subtitles",
    "extract_last_frame",
]
