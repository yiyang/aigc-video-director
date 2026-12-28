"""WAL 模式 SQLite 台账：作业 checkpoint、事件日志、内容寻址素材索引。"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from aigc_director.domain.enums import AssetKind
from aigc_director.domain.errors import JobError
from aigc_director.domain.models import Asset, JobRecord


class JobStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def _init(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS job_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    at TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    message TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_job_events_unique ON job_events(job_id, message);
                CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id, id);
                CREATE TABLE IF NOT EXISTS assets (
                    digest TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    mime TEXT NOT NULL,
                    width INTEGER,
                    height INTEGER,
                    metadata TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_assets_kind ON assets(kind);
            """)
            self._conn.commit()

    def save_job(self, job: JobRecord) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO jobs (job_id, status, stage, payload, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    job.job_id, job.status.value, job.stage, job.model_dump_json(),
                    job.created_at.isoformat(), job.updated_at.isoformat(),
                ),
            )
            self._conn.commit()
            for event in job.events:
                self._conn.execute(
                    "INSERT OR IGNORE INTO job_events (job_id, at, stage, message) VALUES (?, ?, ?, ?)",
                    (job.job_id, datetime.now(UTC).isoformat(), job.stage, event),
                )
            self._conn.commit()

    def load_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT payload FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            try:
                return JobRecord.model_validate_json(row["payload"])
            except ValidationError as exc:
                raise JobError(f"作业 checkpoint 损坏: {job_id}") from exc

    def list_jobs(self, limit: int = 50) -> list[JobRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload FROM jobs ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        result: list[JobRecord] = []
        for row in rows:
            try:
                result.append(JobRecord.model_validate_json(row["payload"]))
            except ValidationError:
                continue
        return result

    def events(self, job_id: str) -> list[dict[str, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT at, stage, message FROM job_events WHERE job_id = ? ORDER BY id", (job_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def register_asset(self, asset: Asset) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO assets "
                "(digest, kind, path, size_bytes, mime, width, height, metadata, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    asset.digest, asset.kind.value, asset.path, asset.size_bytes, asset.mime,
                    asset.width, asset.height, json.dumps(asset.metadata, ensure_ascii=False),
                    asset.created_at.isoformat(),
                ),
            )
            self._conn.commit()

    def get_asset(self, digest: str) -> Asset | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM assets WHERE digest = ?", (digest,)).fetchone()
        return self._row_to_asset(row) if row else None

    def list_assets(self, kind: AssetKind | None = None, limit: int = 100) -> list[Asset]:
        with self._lock:
            if kind is None:
                rows = self._conn.execute(
                    "SELECT * FROM assets ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM assets WHERE kind = ? ORDER BY created_at DESC LIMIT ?",
                    (kind.value, limit),
                ).fetchall()
        return [self._row_to_asset(r) for r in rows]

    @staticmethod
    def _row_to_asset(row: sqlite3.Row) -> Asset:
        return Asset(
            digest=row["digest"],
            kind=AssetKind(row["kind"]),
            path=row["path"],
            size_bytes=row["size_bytes"],
            mime=row["mime"],
            width=row["width"],
            height=row["height"],
            metadata=json.loads(row["metadata"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> JobStore:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
