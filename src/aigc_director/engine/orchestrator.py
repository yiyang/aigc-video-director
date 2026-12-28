"""可 checkpoint、可续跑的确定性视频生产流水线。

阶段：created → planned → storyboarded → rendering → completed
纯代码路径无需任何外部 API；若注入 LLM，则仅用于剧本分镜增强，失败自动降级。
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from aigc_director.assets.registry import AssetRegistry
from aigc_director.domain.enums import AssetKind, JobStatus, TransitionKind
from aigc_director.domain.errors import DirectorError, JobError
from aigc_director.domain.models import (
    JobRecord,
    RenderArtifact,
    Storyboard,
    StoryInput,
    Timeline,
)
from aigc_director.render.ffmpeg import (
    burn_subtitles,
    concat_segments,
    extract_last_frame,
    ffmpeg_available,
    make_clip_from_frame,
)
from aigc_director.render.vector import VectorFrameRenderer
from aigc_director.script.composer import StoryboardComposer, validate_storyboard
from aigc_director.script.llm import ScriptLLM
from aigc_director.script.styles import get_style
from aigc_director.settings import Settings
from aigc_director.storage.sqlite import JobStore
from aigc_director.timeline.planner import DurationPlan, plan_duration
from aigc_director.timeline.timeline import build_timeline, render_srt


class DirectorEngine:
    def __init__(
        self,
        settings: Settings | None = None,
        store: JobStore | None = None,
        registry: AssetRegistry | None = None,
        composer: StoryboardComposer | None = None,
        renderer: VectorFrameRenderer | None = None,
        llm: ScriptLLM | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.settings.validate()
        self.store = store or JobStore(self.settings.data_dir / "director.db")
        self.registry = registry or AssetRegistry(self.settings.data_dir / "assets")
        self.composer = composer or StoryboardComposer(llm=llm)
        self.renderer = renderer or VectorFrameRenderer()
        self.output_dir = self.settings.output_dir

    @staticmethod
    def _job_id(story: StoryInput) -> str:
        stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        digest = hashlib.sha256(story.model_dump_json().encode()).hexdigest()[:8]
        return f"job-{stamp}-{digest}"

    def create_job(self, story: StoryInput) -> JobRecord:
        job = JobRecord(job_id=self._job_id(story), input=story)
        job.events.append(f"{job.created_at.isoformat()} created: 作业创建，配置已脱敏")
        self.store.save_job(job)
        return job

    def _require(self, job_id: str) -> JobRecord:
        job = self.store.load_job(job_id)
        if job is None:
            raise JobError(f"作业不存在: {job_id}")
        return job

    def plan(self, job_id: str) -> DurationPlan:
        job = self._require(job_id)
        if job.status is JobStatus.CREATED:
            story = job.input
            plan = plan_duration(
                target_total_sec=story.target_duration_sec,
                tolerance_sec=story.tolerance_sec,
                allowed_durations=self.settings.segment_duration_options,
                min_duration_sec=self.settings.min_segment_sec,
                max_segments=story.max_segments,
                prefer_more_cuts=story.rhythm_style.value == "manju",
            )
            job.transition(JobStatus.PLANNED, note=f"规划 {plan.segment_count} 镜，共 {plan.planned_total}s")
            self.store.save_job(job)
            return plan
        return plan_duration(
            target_total_sec=job.input.target_duration_sec,
            tolerance_sec=job.input.tolerance_sec,
            allowed_durations=self.settings.segment_duration_options,
            min_duration_sec=self.settings.min_segment_sec,
            max_segments=job.input.max_segments,
            prefer_more_cuts=job.input.rhythm_style.value == "manju",
        )

    def storyboard(self, job_id: str) -> Storyboard:
        job = self._require(job_id)
        if job.status is JobStatus.CREATED:
            self.plan(job_id)
            job = self._require(job_id)
        if job.status is JobStatus.PLANNED:
            plan = self.plan(job_id)
            board = self.composer.compose(job.input, plan)
            get_style(board.style_key)  # 提前校验风格合法，未知风格抛 ScriptError
            timeline = build_timeline(
                board,
                plan,
                fps=self.settings.fps,
                target_duration_sec=job.input.target_duration_sec,
                tolerance_sec=job.input.tolerance_sec,
            )
            quality = validate_storyboard(
                board,
                target_duration_sec=job.input.target_duration_sec,
                tolerance_sec=job.input.tolerance_sec,
                in_tolerance=timeline.in_tolerance,
            )
            job.storyboard = board
            job.timeline = timeline
            job.quality = quality
            job.transition(JobStatus.STORYBOARDED, note=f"分镜完成，质检 {quality.score:.0f} 分")
            self.store.save_job(job)
            return board
        if job.storyboard is None:
            raise JobError(f"作业 {job_id} 缺少分镜数据")
        return job.storyboard

    def _write_manifest(self, job: JobRecord, out_dir: Path) -> RenderArtifact:
        manifest = {
            "job_id": job.job_id,
            "status": job.status.value,
            "generated_at": datetime.now(UTC).isoformat(),
            "input": job.input.model_dump(mode="json", exclude={"script_prompt"}),
            "storyboard": job.storyboard.model_dump(mode="json") if job.storyboard else None,
            "timeline": job.timeline.model_dump(mode="json") if job.timeline else None,
            "quality": job.quality.model_dump(mode="json") if job.quality else None,
            "artifacts": [a.model_dump(mode="json") for a in job.artifacts],
            "settings": self.settings.redacted(),
        }
        path = out_dir / "manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        asset = self.registry.store_file(path, AssetKind.STORYBOARD, {"manifest": True})
        self.store.register_asset(asset)
        return RenderArtifact(kind=AssetKind.STORYBOARD, path=path.as_posix(), size_bytes=path.stat().st_size)

    def render(self, job_id: str, burn_srt: bool = True) -> JobRecord:
        """把分镜渲染成真实帧、片段与最终 MP4，并登记所有素材。"""
        job = self._require(job_id)
        if job.status is JobStatus.CREATED or job.status is JobStatus.PLANNED:
            self.storyboard(job_id)
            job = self._require(job_id)
        if job.status is not JobStatus.STORYBOARDED:
            return job
        assert job.storyboard is not None

        if not ffmpeg_available():
            raise JobError("未检测到 ffmpeg/ffprobe，无法渲染视频；帧渲染仍可使用 VectorFrameRenderer")

        out_dir = self.output_dir / (job.input.output_name or job.job_id)
        frames_dir = out_dir / "frames"
        clips_dir = out_dir / "clips"
        frames_dir.mkdir(parents=True, exist_ok=True)
        clips_dir.mkdir(parents=True, exist_ok=True)

        job.transition(JobStatus.RENDERING, note="开始逐镜渲染")
        self.store.save_job(job)
        timeline: Timeline | None = None
        try:
            style = get_style(job.storyboard.style_key)
            board = job.storyboard
            plan = self.plan(job_id)
            timeline = build_timeline(
                board,
                plan,
                fps=self.settings.fps,
                target_duration_sec=job.input.target_duration_sec,
                tolerance_sec=job.input.tolerance_sec,
            )
            job.timeline = timeline

            clip_paths: list[Path] = []
            last_frame_path: Path | None = None
            for shot in board.shots:
                frame_path = frames_dir / f"shot_{shot.number:03d}.png"
                frame_asset = self.renderer.render(
                    shot, style, frame_path,
                    aspect=board.aspect_ratio,
                    project_id=board.project_id,
                )
                # 尾帧续接：复用上一镜尾帧做交接素材登记，并在本镜帧上混合过渡色
                if shot.transition is TransitionKind.TAILFRAME_CONTINUE and last_frame_path is not None:
                    blend_frame = Image.blend(
                        Image.open(last_frame_path).convert("RGB"),
                        Image.open(frame_path).convert("RGB"),
                        0.82,
                    )
                    blend_frame.save(frame_path, format="PNG", optimize=True)
                    frame_asset = self.registry.store_file(
                        frame_path, AssetKind.FRAME,
                        {"shot_number": shot.number, "tailframe_continue": True},
                        width=frame_asset.width, height=frame_asset.height,
                    )
                self.store.register_asset(frame_asset)
                job.artifacts.append(RenderArtifact(
                    kind=AssetKind.FRAME, path=frame_asset.path, size_bytes=frame_asset.size_bytes,
                ))

                clip_path = clips_dir / f"shot_{shot.number:03d}.mp4"
                make_clip_from_frame(frame_path, shot.duration_sec, clip_path, fps=self.settings.fps)
                clip_asset = self.registry.store_file(
                    clip_path, AssetKind.VIDEO,
                    {"shot_number": shot.number, "duration_sec": shot.duration_sec},
                )
                self.store.register_asset(clip_asset)
                job.artifacts.append(RenderArtifact(
                    kind=AssetKind.VIDEO, path=clip_path.as_posix(),
                    size_bytes=clip_path.stat().st_size, duration_ms=shot.duration_sec * 1000,
                ))
                clip_paths.append(clip_path)

                tail = clips_dir / f"shot_{shot.number:03d}_tail.png"
                last_frame_path = extract_last_frame(clip_path, tail)
                self.store.register_asset(self.registry.store_file(
                    tail, AssetKind.FRAME, {"shot_number": shot.number, "role": "tailframe"}
                ))

            srt_text = render_srt(timeline)
            srt_path = out_dir / "subtitles.srt"
            srt_path.write_text(srt_text, encoding="utf-8")
            srt_asset = self.registry.store_file(srt_path, AssetKind.SUBTITLE)
            self.store.register_asset(srt_asset)
            job.artifacts.append(RenderArtifact(
                kind=AssetKind.SUBTITLE, path=srt_path.as_posix(), size_bytes=srt_path.stat().st_size,
            ))

            merged = out_dir / "final.mp4"
            concat_segments(
                clip_paths, merged, fps=self.settings.fps,
                force_no_audio=self.settings.force_no_audio or job.input.force_no_audio,
            )
            if burn_srt and srt_text.strip():
                burned = out_dir / "final_subtitled.mp4"
                try:
                    burn_subtitles(merged, srt_path, burned)
                    merged = burned
                except DirectorError:
                    # libass 不可用时保留无烧录成片 + 独立 SRT，不假装成功
                    pass

            job.artifacts.append(RenderArtifact(
                kind=AssetKind.VIDEO, path=merged.as_posix(), size_bytes=merged.stat().st_size,
                duration_ms=int(timeline.total_ms),
            ))
            job.transition(
                JobStatus.COMPLETED,
                note=f"渲染完成：{len(board.shots)} 镜，{timeline.total_sec:.1f}s，{merged.name}",
            )
            self.store.save_job(job)
            self._write_manifest(job, out_dir)
            return job
        except Exception as exc:  # noqa: BLE001 - 任何流水线异常都必须落 checkpoint
            job.error = f"{type(exc).__name__}: {exc}"
            job.transition(JobStatus.FAILED, note=job.error)
            self.store.save_job(job)
            raise

    def run(self, story: StoryInput, burn_srt: bool = True) -> JobRecord:
        job = self.create_job(story)
        return self.render(job.job_id, burn_srt=burn_srt)

    def resume(self, job_id: str, burn_srt: bool = True) -> JobRecord:
        job = self._require(job_id)
        if job.status in (JobStatus.RENDERING, JobStatus.STORYBOARDED, JobStatus.PLANNED, JobStatus.CREATED):
            return self.render(job_id, burn_srt=burn_srt)
        return job

    def get_job(self, job_id: str) -> JobRecord:
        return self._require(job_id)

    def list_jobs(self, limit: int = 50) -> list[JobRecord]:
        return self.store.list_jobs(limit)
