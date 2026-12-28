"""Voice-first timeline builder: narration alignment → shot clips.

This replaces the legacy 4/5-second duration solver entirely. Shot boundaries
come from the spoken lines (start/end of aligned audio), padded deterministically.
"""

from __future__ import annotations

from avd.config.models import ProjectConfig, TimelineConfig
from avd.domain.dsl import clip_hash, validate_project
from avd.domain.scene import Clip, Element, NarrationLine, Project, Shot, Track
from avd.timeline.templates import render_shot_elements


def derive_shot_bounds(
    shots: list[Shot],
    lines: list[NarrationLine],
    cfg: TimelineConfig,
) -> list[tuple[Shot, int, int]]:
    """Compute (shot, start_ms, duration_ms) from aligned narration timings."""
    by_id = {ln.id: ln for ln in lines}
    ordered = sorted(shots, key=lambda s: (s.order, s.id))
    starts: list[int] = []
    ends: list[int] = []
    cursor = 0
    for idx, shot in enumerate(ordered):
        matched = [by_id[nid] for nid in shot.narration_ids if nid in by_id]
        if matched:
            start = min(ln.start_ms for ln in matched)
            end = max(ln.end_ms for ln in matched)
        else:
            start = cursor
            end = cursor + 1500
        pad = cfg.shot_padding_ms if idx > 0 else 0
        start_ms = max(0, start, cursor + pad)
        starts.append(start_ms)
        ends.append(max(start_ms + cfg.min_shot_ms, end))
        cursor = ends[-1]

    # Two-pass: extend each clip to the next clip's start so there are no black gaps.
    bounds: list[tuple[Shot, int, int]] = []
    for idx, shot in enumerate(ordered):
        start_ms = starts[idx]
        end_ms = starts[idx + 1] if idx + 1 < len(ordered) else ends[idx]
        duration_ms = max(cfg.min_shot_ms, end_ms - start_ms)
        if cfg.max_shot_ms is not None:
            duration_ms = min(cfg.max_shot_ms, duration_ms)
        if cfg.snap_to_beat and cfg.beat_interval_ms > 0:
            duration_ms = max(
                cfg.min_shot_ms,
                round(duration_ms / cfg.beat_interval_ms) * cfg.beat_interval_ms,
            )
        bounds.append((shot, start_ms, duration_ms))
    return bounds


def _background_elements(
    project: Project,
    shot: Shot,
    width: int,
    height: int,
) -> list[Element]:
    """Build the background layer: an image (real or AI) plus an optional scrim.

    The image sits behind everything else (``z = -10``) and the scrim above it
    (``z = -9``) so vector text stays readable over a busy photo.
    """
    asset_id = shot.background_asset_id
    if not asset_id:
        return []
    asset = project.assets.get(asset_id)
    if asset is None:
        return []

    elements = [
        Element(
            id=f"{shot.id}-bg",
            kind="image",
            x=0,
            y=0,
            width=width,
            height=height,
            asset_id=asset_id,
            data={"src": asset.path},
            opacity=shot.background_opacity,
            z=-10,
        )
    ]
    if shot.background_scrim > 0:
        elements.append(
            Element(
                id=f"{shot.id}-bg-scrim",
                kind="rect",
                x=0,
                y=0,
                width=width,
                height=height,
                color="bg",
                opacity=shot.background_scrim,
                z=-9,
            )
        )
    return elements


def _elements_for_clip(project: Project, shot: Shot, lines: list[NarrationLine]) -> list[Element]:
    """Compose a shot's layers: background media, then the vector layer."""
    elements: list[Element] = []
    elements.extend(_background_elements(project, shot, project.width, project.height))

    if shot.source == "vector" or shot.background_asset_id:
        # The vector layer always renders: it carries the narration text and
        # infographics, whether or not there is a photo behind it.
        elements.extend(
            render_shot_elements(shot, lines, project.width, project.height, project.style)
        )
        return elements

    asset_id = shot.snapshot_id or shot.asset_id
    if asset_id and asset_id in project.assets:
        asset = project.assets[asset_id]
        elements.append(
            Element(
                id=f"{shot.id}-media",
                kind="image",
                x=0,
                y=0,
                width=project.width,
                height=project.height,
                asset_id=asset_id,
                data={"src": asset.path},
                z=-10,
            )
        )
        return elements

    # Missing asset: explicit placeholder instead of a silent blank frame.
    elements.extend(
        [
            Element(
                id=f"{shot.id}-placeholder",
                kind="rect",
                x=round(project.width * 0.1),
                y=round(project.height * 0.42),
                width=round(project.width * 0.8),
                height=round(project.height * 0.14),
                radius=16,
                color="surface",
            ),
            Element(
                id=f"{shot.id}-placeholder-text",
                kind="text",
                x=round(project.width * 0.12),
                y=round(project.height * 0.45),
                width=round(project.width * 0.76),
                height=round(project.height * 0.08),
                text=f"待入库素材：{shot.source} / {shot.title[:20]}",
                font_token="caption",
                color="warn",
            ),
        ]
    )
    return elements


def build_timeline(project: Project, cfg: ProjectConfig | None = None) -> Project:
    """Rebuild the visual track from shots + aligned narrations (idempotent)."""
    timeline_cfg = cfg.timeline if cfg else None
    if timeline_cfg is None:
        from avd.config.models import TimelineConfig

        timeline_cfg = TimelineConfig()

    bounds = derive_shot_bounds(project.shots, project.narrations, timeline_cfg)
    by_id = {ln.id: ln for ln in project.narrations}
    clips: list[Clip] = []
    total = sum(d for _, _, d in bounds)
    for idx, (shot, start_ms, duration_ms) in enumerate(bounds):
        matched = [by_id[nid] for nid in shot.narration_ids if nid in by_id]
        clip = Clip(
            id=f"clip_{shot.id}",
            shot_id=shot.id,
            source=shot.source,
            start_ms=start_ms,
            duration_ms=duration_ms,
            narration_ids=list(shot.narration_ids),
            asset_id=shot.asset_id,
            snapshot_id=shot.snapshot_id,
            elements=_elements_for_clip(project, shot, matched),
            metadata={"progress": round((idx + 1) / max(1, len(bounds)), 4)},
        )
        clips.append(clip)

    visual = next((t for t in project.tracks if t.id == "visual"), None)
    if visual is None:
        visual = Track(id="visual", kind="visual", name="主画面")
        project.tracks.insert(0, visual)
    visual.clips = clips
    for clip in clips:
        clip.content_hash = clip_hash(project, clip.id)
    project.metadata["timeline_total_ms"] = total
    project.metadata["timeline_mode"] = "voice_first" if timeline_cfg.voice_first else "estimated"
    return validate_project(project)
