"""FastAPI workbench: timeline editing, frame preview and incremental render."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from avd.config.models import ProjectConfig
from avd.domain.dsl import save_project
from avd.domain.scene import Project
from avd.orchestration.engine import RenderEngine
from avd.render.svg import render_frame_svg
from avd.timeline.builder import build_timeline

STATIC_DIR = Path(__file__).parent / "static"


class ShotPatch(BaseModel):
    title: str | None = None
    template: str | None = None
    source: str | None = None
    intent: str | None = None
    params: dict[str, Any] | None = None
    background_asset_id: str | None = None
    background_opacity: float | None = None
    background_scrim: float | None = None


def create_app(root: Path, cfg: ProjectConfig, proj: Project) -> FastAPI:
    app = FastAPI(title="AVD Workbench", version="2.0")
    state: dict[str, Any] = {"project": proj, "last_render": None}
    root = Path(root)

    def _persist() -> None:
        build_timeline(state["project"], cfg)
        save_project(state["project"], root / "project.json")

    def _summary() -> dict[str, Any]:
        p: Project = state["project"]
        visual = next((t for t in p.tracks if t.id == "visual"), None)
        shots = {s.id: s.model_dump(mode="json") for s in p.shots}
        return {
            "project_id": p.id,
            "name": p.name,
            "title": p.script.split("\n")[0][:60] if p.script else p.name,
            "duration_ms": p.duration_ms,
            "fps": p.fps,
            "width": p.width,
            "height": p.height,
            "clips": [c.model_dump(mode="json") for c in (visual.clips if visual else [])],
            "shots": shots,
            "narrations": [n.model_dump(mode="json") for n in p.narrations],
            "last_render": state["last_render"],
        }

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        return _summary()

    @app.get("/api/frame")
    def get_frame(t: int = 0) -> Response:
        svg = render_frame_svg(state["project"], max(0, t))
        return Response(content=svg, media_type="image/svg+xml")

    @app.post("/api/shots/{shot_id}")
    def patch_shot(shot_id: str, patch: ShotPatch) -> dict[str, Any]:
        shot = next((s for s in state["project"].shots if s.id == shot_id), None)
        if shot is None:
            raise HTTPException(404, f"分镜不存在: {shot_id}")
        if patch.title is not None:
            shot.title = patch.title
        if patch.template is not None:
            shot.template = patch.template
        if patch.source is not None:
            if patch.source not in ("vector", "stock", "generated"):
                raise HTTPException(400, "source 必须是 vector / stock / generated")
            if patch.source == "generated" and not shot.snapshot_id:
                raise HTTPException(400, "AI 分镜需先通过 avd asset --source generated 采纳快照")
            shot.source = patch.source  # type: ignore[assignment]
        if patch.intent is not None:
            shot.intent = patch.intent
        if patch.params is not None:
            shot.params.update(patch.params)
        if patch.background_asset_id is not None:
            if patch.background_asset_id == "":
                shot.background_asset_id = None
            else:
                if patch.background_asset_id not in state["project"].assets:
                    raise HTTPException(400, f"素材不存在: {patch.background_asset_id}")
                shot.background_asset_id = patch.background_asset_id
                shot.source = state["project"].assets[patch.background_asset_id].source
        if patch.background_opacity is not None:
            shot.background_opacity = max(0.0, min(1.0, patch.background_opacity))
        if patch.background_scrim is not None:
            shot.background_scrim = max(0.0, min(1.0, patch.background_scrim))
        _persist()
        return _summary()

    @app.get("/api/assets")
    def list_assets() -> list[dict[str, Any]]:
        """Assets available for use as a shot's background layer."""
        return [
            {
                "id": a.id,
                "source": a.source,
                "path": a.path,
                "size_bytes": a.size_bytes,
                "created_at": a.created_at,
            }
            for a in state["project"].assets.values()
        ]

    @app.post("/api/render")
    def render() -> dict[str, Any]:
        _persist()
        result = RenderEngine(state["project"], cfg, root).run()
        payload = {
            "run_id": result.run_id,
            "output_mp4": str(result.output_mp4),
            "srt_path": str(result.srt_path),
            "bundle_dir": str(result.bundle_dir),
            "dirty_clips": result.dirty_clips,
            "cached_clips": result.cached_clips,
            "frame_count": result.frame_count,
            "qc": result.qc.__dict__ if result.qc else None,
        }
        state["last_render"] = payload
        return payload

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return app
