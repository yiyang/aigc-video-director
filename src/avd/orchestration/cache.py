"""Clip-level content-hash cache for incremental re-rendering."""

from __future__ import annotations

import shutil
from pathlib import Path

from avd.domain.scene import Clip


class RenderCache:
    def __init__(self, db, cache_dir: str | Path) -> None:
        self.db = db
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def clip_dir(self, clip: Clip) -> Path:
        h = clip.content_hash or "unsaved"
        return self.cache_dir / clip.id / h

    def is_hit(self, clip: Clip, frame_indices: list[int]) -> bool:
        if not clip.content_hash or not frame_indices:
            return False
        d = self.clip_dir(clip)
        manifest = d / "manifest.txt"
        if not manifest.exists():
            return False
        try:
            recorded = int(manifest.read_text(encoding="utf-8").strip().split("frames=")[-1])
        except (ValueError, IndexError, OSError):
            return False
        if recorded != len(frame_indices):
            return False
        return all((d / f"frame_{i:06d}.png").exists() for i in frame_indices)

    def record(self, clip: Clip, frame_dir: Path, frame_indices: list[int]) -> Path:
        target = self.clip_dir(clip)
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        for i in frame_indices:
            src = frame_dir / f"frame_{i:06d}.png"
            if src.exists():
                shutil.copy2(src, target / src.name)
        (target / "manifest.txt").write_text(
            f"clip={clip.id}\nhash={clip.content_hash}\nframes={len(frame_indices)}\n", encoding="utf-8"
        )
        with self.db.connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO render_cache (clip_id, content_hash, svg_path, png_path)
                   VALUES (?, ?, ?, ?)""",
                (clip.id, clip.content_hash or "", str(target), str(target)),
            )
        return target

    def dirty_clips(self, clips: list[Clip], frame_plan: dict[str, list[int]]) -> list[str]:
        return [c.id for c in clips if not self.is_hit(c, frame_plan.get(c.id, []))]
