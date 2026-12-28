"""编排引擎 checkpoint、续跑与端到端渲染测试。"""

import json
from pathlib import Path

import pytest

from aigc_director.domain.enums import JobStatus
from aigc_director.domain.errors import JobError
from aigc_director.domain.models import StoryInput
from aigc_director.engine.orchestrator import DirectorEngine
from aigc_director.render.ffmpeg import duration_sec, ffmpeg_available
from aigc_director.render.vector import VectorFrameRenderer


def _engine(settings, story):
    return DirectorEngine(settings=settings, renderer=VectorFrameRenderer(160, 280))


def test_stage_checkpoints(settings, story):
    engine = _engine(settings, story)
    job = engine.create_job(story)
    assert job.status is JobStatus.CREATED
    plan = engine.plan(job.job_id)
    assert engine.get_job(job.job_id).status is JobStatus.PLANNED
    board = engine.storyboard(job.job_id)
    assert len(board.shots) == plan.segment_count
    assert engine.get_job(job.job_id).status is JobStatus.STORYBOARDED
    assert engine.get_job(job.job_id).timeline is not None
    assert len(engine.list_jobs()) == 1


@pytest.mark.skipif(not ffmpeg_available(), reason="环境缺少 ffmpeg/ffprobe")
def test_end_to_end_render(settings, story):
    engine = _engine(settings, story)
    job = engine.run(story, burn_srt=False)
    assert job.status is JobStatus.COMPLETED, job.error
    assert job.timeline is not None
    final_video = [a for a in job.artifacts if a.kind.value == "video" and "final" in a.path][-1]
    assert abs(duration_sec(final_video.path) - job.timeline.total_sec) < 0.4
    srt = [a for a in job.artifacts if a.kind.value == "subtitle"][-1]
    assert "00:00:00,000 -->" in Path(srt.path).read_text(encoding="utf-8")
    manifest_path = Path(final_video.path).parent / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert "ARK_API_KEY" not in json.dumps(manifest)
    # 幂等 resume
    assert engine.resume(job.job_id).status is JobStatus.COMPLETED


def test_missing_job(settings, story):
    engine = _engine(settings, story)
    with pytest.raises(JobError, match="不存在"):
        engine.get_job("nonexistent")
