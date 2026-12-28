"""Incremental render engine: dirty clips → cached frames → MP4 + SRT + bundle."""

from __future__ import annotations

import hashlib
import json
import shutil
import wave
from dataclasses import dataclass, field
from pathlib import Path

from avd.audio.srt import render_srt
from avd.compose.pipeline import encode_frames
from avd.compose.qc import QCReport, run_qc
from avd.config.models import ProjectConfig
from avd.domain.dsl import save_project, validate_project
from avd.domain.scene import Clip, Project
from avd.orchestration.cache import RenderCache
from avd.render.svg import render_frame_svg
from avd.storage.assets import AssetLibrary
from avd.storage.db import Database


@dataclass
class RenderResult:
    output_mp4: Path
    srt_path: Path
    bundle_dir: Path
    dirty_clips: list[str] = field(default_factory=list)
    cached_clips: list[str] = field(default_factory=list)
    frame_count: int = 0
    qc: QCReport | None = None
    run_id: str = ""


class RenderEngine:
    """Renders only clips whose content hash changed; reuses cached PNG frames."""

    def __init__(self, project: Project, cfg: ProjectConfig, root_dir: str | Path) -> None:
        self.project = validate_project(project)
        self.cfg = cfg
        self.root = Path(root_dir)
        self.storage = cfg.storage
        self.db = Database(self.root / self.storage.db_path, wal=self.storage.wal_mode)
        self.cache = RenderCache(self.db, self.root / self.storage.cache_dir)
        self.assets = AssetLibrary(self.db, self.root / self.storage.asset_dir)
        self.render_dir = self.root / self.storage.render_dir
        self.audio_dir = self.root / self.storage.audio_dir
        self.output_dir = self.root / self.storage.output_dir

    def _frame_plan(self, clips: list[Clip]) -> tuple[int, dict[str, list[int]], dict[int, Clip]]:
        """Map global frame indices to clips using absolute timeline time.

        Using global frame times (instead of rounding each clip independently)
        keeps encoded duration equal to project duration within half a frame,
        while still allowing per-clip cache invalidation.
        """
        fps = self.project.fps
        total = max(1, round(self.project.duration_ms * fps / 1000))
        plan: dict[str, list[int]] = {c.id: [] for c in clips}
        owner: dict[int, Clip] = {}
        visual_clips = sorted(clips, key=lambda c: c.start_ms)
        for frame_idx in range(total):
            t_ms = round(frame_idx * 1000 / fps)
            clip = next(
                (c for c in visual_clips if c.start_ms <= t_ms < c.end_ms),
                visual_clips[-1] if visual_clips else None,
            )
            if clip is not None:
                plan[clip.id].append(frame_idx)
                owner[frame_idx] = clip
        return total, plan, owner

    def _silent_track(self, path: Path) -> Path:
        """A full-length silent PCM track keeps A/V sync deterministic in offline mode."""
        duration_ms = self.project.duration_ms
        sr = self.cfg.audio.sample_rate
        channels = self.cfg.audio.channels
        frames = max(1, round(duration_ms * sr / 1000))
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.writeframes(b"\x00\x00" * frames * channels)
        return path

    def _resolve_audio_track(self) -> tuple[Path | None, bool]:
        """Pick the audio track to mux into the video.

        Returns ``(track_path, has_audio)``. A synthesized master track wins
        when it exists; otherwise a silent track keeps A/V sync deterministic.
        """
        if self.cfg.compose.audio_codec == "none":
            return None, False
        master = self.audio_dir / "master.wav"
        if master.exists() and master.stat().st_size > 44:
            return master, True
        if self.cfg.audio.tts_backend == "silent":
            return self._silent_track(self.render_dir / "master.wav"), True
        return None, False

    def _render_clip_frames(self, clip: Clip, frame_indices: list[int]) -> Path:
        """Render one clip's global frames into its cache directory.

        Frames are content-addressed before rasterization: a static card
        produces the same SVG on every frame, so the PNG is generated once
        and reused. This is what keeps a 40-second render in seconds rather
        than minutes.
        """
        target = self.cache.clip_dir(clip)
        if self.cache.is_hit(clip, frame_indices):
            return target
        tmp_dir = self.render_dir / "tmp" / clip.id
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        fps = self.project.fps
        import cairosvg

        rendered: dict[str, Path] = {}
        for i in frame_indices:
            t_ms = round(i * 1000 / fps)
            svg = render_frame_svg(self.project, t_ms)
            digest = hashlib.sha256(svg.encode("utf-8")).hexdigest()
            png_path = tmp_dir / f"frame_{i:06d}.png"
            cached_png = rendered.get(digest)
            if cached_png is not None:
                shutil.copy2(cached_png, png_path)
                continue
            svg_path = tmp_dir / f"frame_{i:06d}.svg"
            svg_path.write_text(svg, encoding="utf-8")
            cairosvg.svg2png(url=str(svg_path), write_to=str(svg_path.with_suffix(".png")))
            shutil.move(str(svg_path.with_suffix(".png")), str(png_path))
            rendered[digest] = png_path
        return self.cache.record(clip, tmp_dir, frame_indices)

    def _assemble_frames(self, clips: list[Clip], total_frames: int, owner: dict[int, Clip]) -> Path:
        seq_dir = self.render_dir / "sequence"
        if seq_dir.exists():
            shutil.rmtree(seq_dir)
        seq_dir.mkdir(parents=True, exist_ok=True)
        cache_dirs = {c.id: self.cache.clip_dir(c) for c in clips}
        for i in range(total_frames):
            clip = owner.get(i)
            if clip is None:
                continue
            src = cache_dirs[clip.id] / f"frame_{i:06d}.png"
            if src.exists():
                shutil.copy2(src, seq_dir / f"frame_{i:06d}.png")
        return seq_dir

    def _export_bundle(self, srt_path: Path) -> Path:
        bundle = self.output_dir / "bundle"
        bundle.mkdir(parents=True, exist_ok=True)
        save_project(self.project, bundle / "project.json")
        (bundle / "config.json").write_text(self.cfg.to_json() + "\n", encoding="utf-8")
        shutil.copy2(srt_path, bundle / "subtitles.srt")
        manifest = {
            "project_id": self.project.id,
            "name": self.project.name,
            "duration_ms": self.project.duration_ms,
            "assets": {k: v.model_dump(mode="json") for k, v in self.project.assets.items()},
        }
        (bundle / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return bundle

    def run(self, *, skip_qc: bool = False) -> RenderResult:
        import uuid

        run_id = uuid.uuid4().hex[:12]
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.render_dir.mkdir(parents=True, exist_ok=True)
        visual = next((t for t in self.project.tracks if t.id == "visual"), None)
        clips = visual.clips if visual else []
        total_frames, frame_plan, owner = self._frame_plan(clips)
        dirty = self.cache.dirty_clips(clips, frame_plan)
        cached = [c.id for c in clips if c.id not in dirty]

        for clip in clips:
            if clip.id in dirty:
                self._render_clip_frames(clip, frame_plan[clip.id])
        seq_dir = self._assemble_frames(clips, total_frames, owner)

        srt_path = self.output_dir / f"{self.project.id}.srt"
        srt_path.write_text(render_srt(self.project.narrations), encoding="utf-8")
        output_mp4 = self.output_dir / f"{self.project.id}.mp4"

        audio_track, use_audio = self._resolve_audio_track()
        encode_frames(
            seq_dir,
            output_mp4,
            fps=self.project.fps,
            render=self.cfg.render,
            compose=self.cfg.compose,
            audio=self.cfg.audio,
            audio_track=audio_track,
        )
        qc = None if skip_qc else run_qc(
            output_mp4,
            self.cfg.compose,
            expected_duration_sec=self.project.duration_ms / 1000,
            expect_audio=use_audio,
        )
        bundle = self._export_bundle(srt_path)

        with self.db.connect() as conn:
            conn.execute(
                """INSERT INTO runs (id, project_id, status, dirty_clips_json, output_path, qc_json, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, datetime('now'))""",
                (
                    run_id,
                    self.project.id,
                    "ok" if (qc is None or qc.ok) else "qc_failed",
                    json.dumps(dirty),
                    str(output_mp4),
                    json.dumps(qc.__dict__, ensure_ascii=False) if qc else None,
                ),
            )
        return RenderResult(
            output_mp4=output_mp4,
            srt_path=srt_path,
            bundle_dir=bundle,
            dirty_clips=dirty,
            cached_clips=cached,
            frame_count=total_frames,
            qc=qc,
            run_id=run_id,
        )
