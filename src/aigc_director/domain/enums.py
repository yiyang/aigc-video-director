"""领域枚举。"""

from enum import StrEnum


class JobStatus(StrEnum):
    CREATED = "created"
    PLANNED = "planned"
    STORYBOARDED = "storyboarded"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RhythmStyle(StrEnum):
    MANJU = "manju"      # 漫剧：高频分镜、夸张节奏
    MOVIE = "movie"      # 电影：连贯镜头、克制节奏


class TransitionKind(StrEnum):
    HARD_CUT = "hard_cut"
    TAILFRAME_CONTINUE = "tailframe_continue"
    FADE = "fade"


class ShotKind(StrEnum):
    ESTABLISHING = "establishing"   # 建置/全景
    DETAIL = "detail"               # 细节特写
    CONFLICT = "conflict"           # 冲突/动作
    REVEAL = "reveal"               # 揭示/反转
    CLOSING = "closing"             # 收束


class AspectRatio(StrEnum):
    VERTICAL = "9:16"
    SQUARE = "1:1"
    LANDSCAPE = "16:9"


class AssetKind(StrEnum):
    FRAME = "frame"
    AUDIO = "audio"
    SUBTITLE = "subtitle"
    VIDEO = "video"
    STORYBOARD = "storyboard"
