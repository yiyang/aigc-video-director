"""领域异常层次。"""


class DirectorError(Exception):
    """所有业务异常的基类。"""


class PlanningError(DirectorError):
    """时长规划或时间轴计算失败。"""


class ScriptError(DirectorError):
    """剧本结构化或分镜校验失败。"""


class RenderError(DirectorError):
    """帧渲染或 FFmpeg 合成失败。"""


class AssetError(DirectorError):
    """素材注册表读写失败。"""


class JobError(DirectorError):
    """作业状态流转或 checkpoint 错误。"""


class InvalidTransition(JobError):
    """非法状态迁移。"""
