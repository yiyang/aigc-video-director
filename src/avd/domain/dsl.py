"""Scene DSL serialization, referential validation and canonical hashing."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from avd.domain.scene import Project


class DSLValidationError(ValueError):
    """Raised when a project document violates semantic constraints."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("场景 DSL 校验失败:\n  - " + "\n  - ".join(errors))


def validate_project(project: Project) -> Project:
    """Check cross-entity invariants that Pydantic field validators cannot see."""
    errors: list[str] = []

    track_ids: set[str] = set()
    clip_ids: set[str] = set()
    element_ids: set[str] = set()
    narration_ids: set[str] = set()
    shot_ids: set[str] = set()
    known_narrations = {ln.id for ln in project.narrations}

    for shot in project.shots:
        if shot.id in shot_ids:
            errors.append(f"分镜 id 重复: {shot.id}")
        shot_ids.add(shot.id)
        for nid in shot.narration_ids:
            if nid not in known_narrations:
                errors.append(f"分镜 {shot.id} 引用了不存在的旁白 {nid}")
        if shot.asset_id and shot.asset_id not in project.assets:
            errors.append(f"分镜 {shot.id} 引用了不存在的素材 {shot.asset_id}")
        if shot.snapshot_id and shot.snapshot_id not in project.assets:
            errors.append(f"分镜 {shot.id} 引用了不存在的快照 {shot.snapshot_id}")
        if shot.source == "generated" and not shot.snapshot_id:
            errors.append(f"AI 分镜 {shot.id} 尚未采纳快照（确定性要求采纳即入库）")

    for track in project.tracks:
        if track.id in track_ids:
            errors.append(f"轨道 id 重复: {track.id}")
        track_ids.add(track.id)
        for clip in track.clips:
            if clip.id in clip_ids:
                errors.append(f"片段 id 重复: {clip.id}")
            clip_ids.add(clip.id)
            if clip.shot_id and clip.shot_id not in shot_ids:
                errors.append(f"片段 {clip.id} 引用了不存在的分镜 {clip.shot_id}")
            if clip.snapshot_id and clip.snapshot_id not in project.assets:
                errors.append(f"片段 {clip.id} 引用了不存在的快照 {clip.snapshot_id}")
            if project.scenes and not any(
                s.start_ms <= clip.start_ms and clip.end_ms <= s.end_ms for s in project.scenes
            ):
                errors.append(f"片段 {clip.id} 未被任何场景完整覆盖")
            for element in clip.elements:
                if element.id in element_ids:
                    errors.append(f"元素 id 重复: {element.id}")
                element_ids.add(element.id)
                if element.disappear_ms is not None and element.disappear_ms > clip.duration_ms:
                    errors.append(f"元素 {element.id} 消失时间超出所属片段 {clip.id}")
                if element.asset_id and element.asset_id not in project.assets:
                    errors.append(f"元素 {element.id} 引用了不存在的素材 {element.asset_id}")
            for nid in clip.narration_ids:
                if nid not in known_narrations:
                    errors.append(f"片段 {clip.id} 引用了不存在的旁白 {nid}")

    for line in project.narrations:
        if line.id in narration_ids:
            errors.append(f"旁白 id 重复: {line.id}")
        narration_ids.add(line.id)
        if line.end_ms > project.duration_ms:
            errors.append(f"旁白 {line.id} 超出项目总时长")

    ordered_scenes = sorted(project.scenes, key=lambda s: s.start_ms)
    for prev, nxt in zip(ordered_scenes, ordered_scenes[1:]):
        if prev.end_ms > nxt.start_ms:
            errors.append(f"场景重叠: {prev.id} 与 {nxt.id}")

    if errors:
        raise DSLValidationError(errors)
    return project


def canonical_json(project: Project) -> str:
    """Stable serialization used for content-addressed caching."""
    return json.dumps(
        project.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def project_hash(project: Project, algorithm: str = "sha256") -> str:
    """Content hash of the whole project document."""
    digest = hashlib.new(algorithm)
    digest.update(canonical_json(project).encode("utf-8"))
    return digest.hexdigest()


def clip_hash(project: Project, clip_id: str, algorithm: str = "sha256") -> str:
    """Content hash of one clip, including the style tokens that affect its look."""
    clip = project.find_clip(clip_id)
    if clip is None:
        raise KeyError(f"片段不存在: {clip_id}")
    payload: dict[str, Any] = {
        "clip": clip.model_dump(mode="json"),
        "width": project.width,
        "height": project.height,
        "fps": project.fps,
        "style": project.style.model_dump(mode="json"),
    }
    digest = hashlib.new(algorithm)
    digest.update(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    return digest.hexdigest()


def apply_render_config(project: Project, cfg) -> Project:
    """Make the project adopt the render settings from the config.

    ``config.render`` is the single source of truth for output geometry.
    Without this sync, changing the config silently leaves the project at
    its old resolution and the render ignores the new setting.
    """
    project.width = cfg.render.width
    project.height = cfg.render.height
    project.fps = cfg.render.fps
    return project


def save_project(project: Project, path: str | Path) -> Path:
    validate_project(project)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(project.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def load_project(path: str | Path, *, validate: bool = True) -> Project:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        project = Project.model_validate(raw)
    except ValidationError as exc:
        raise DSLValidationError([f"schema 错误: {exc}"]) from exc
    return validate_project(project) if validate else project
