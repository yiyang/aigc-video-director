"""Content-addressed asset library and adopted AI snapshots."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import shutil
from pathlib import Path

from avd.domain.scene import Asset


def hash_file(path: str | Path, algorithm: str = "sha256") -> str:
    digest = hashlib.new(algorithm)
    with Path(path).open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class AssetLibrary:
    """Deduplicates files by checksum; snapshots are immutable once adopted."""

    def __init__(self, db, asset_dir: str | Path, *, algorithm: str = "sha256") -> None:
        self.db = db
        self.asset_dir = Path(asset_dir)
        self.asset_dir.mkdir(parents=True, exist_ok=True)
        self.algorithm = algorithm

    def _store_copy(self, path: Path, digest: str) -> Path:
        ext = path.suffix.lower()
        target = self.asset_dir / f"{digest}{ext}"
        if not target.exists():
            shutil.copy2(path, target)
        return target

    def register(
        self,
        path: str | Path,
        *,
        source: str = "stock",
        asset_id: str | None = None,
        snapshot_of: str | None = None,
        prompt: str | None = None,
        model: str | None = None,
        tags: list[str] | None = None,
    ) -> Asset:
        src = Path(path)
        if not src.exists():
            raise FileNotFoundError(src)
        digest = hash_file(src, self.algorithm)
        with self.db.connect() as conn:
            existing = conn.execute(
                """SELECT * FROM assets
                   WHERE sha256 = ? AND source = ? AND COALESCE(snapshot_of, '') = ?""",
                (digest, source, snapshot_of or ""),
            ).fetchone()
            if existing:
                row = dict(existing)
                row["tags"] = json.loads(row.pop("tags_json"))
                return Asset(**row)

        stored = self._store_copy(src, digest)
        asset = Asset(
            id=asset_id or digest[:16],
            path=str(stored.resolve()),
            sha256=digest,
            mime_type=mimetypes.guess_type(stored.name)[0] or "application/octet-stream",
            size_bytes=stored.stat().st_size,
            source=source,  # type: ignore[arg-type]
            snapshot_of=snapshot_of,
            prompt=prompt,
            model=model,
            tags=tags or [],
        )
        with self.db.connect() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO assets
                   (id, sha256, path, mime_type, size_bytes, source, snapshot_of, prompt, model, tags_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    asset.id,
                    asset.sha256,
                    asset.path,
                    asset.mime_type,
                    asset.size_bytes,
                    asset.source,
                    asset.snapshot_of,
                    asset.prompt,
                    asset.model,
                    json.dumps(asset.tags, ensure_ascii=False),
                ),
            )
        return asset

    def adopt_snapshot(
        self,
        shot_id: str,
        path: str | Path,
        *,
        prompt: str | None = None,
        model: str | None = None,
    ) -> Asset:
        """Freeze an accepted AI generation so future renders never re-call the model."""
        return self.register(
            path,
            source="generated",
            asset_id=f"snap_{shot_id}",
            snapshot_of=shot_id,
            prompt=prompt,
            model=model,
            tags=["snapshot"],
        )

    def get(self, asset_id: str) -> Asset | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["tags"] = json.loads(data.pop("tags_json"))
        return Asset(**data)

    def list(self, *, source: str | None = None) -> list[Asset]:
        sql = "SELECT * FROM assets"
        params: tuple = ()
        if source:
            sql += " WHERE source = ?"
            params = (source,)
        with self.db.connect() as conn:
            rows = conn.execute(sql + " ORDER BY created_at DESC", params).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            data["tags"] = json.loads(data.pop("tags_json"))
            result.append(Asset(**data))
        return result
