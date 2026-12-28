"""Versioned SQLite schema with WAL support and idempotent migrations."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA_VERSION = 1

MIGRATIONS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS assets (
        id TEXT PRIMARY KEY,
        sha256 TEXT NOT NULL,
        path TEXT NOT NULL,
        mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
        size_bytes INTEGER NOT NULL DEFAULT 0,
        source TEXT NOT NULL DEFAULT 'stock',
        snapshot_of TEXT,
        prompt TEXT,
        model TEXT,
        width INTEGER,
        height INTEGER,
        duration_ms INTEGER,
        tags_json TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE INDEX IF NOT EXISTS idx_assets_sha ON assets(sha256);
    CREATE INDEX IF NOT EXISTS idx_assets_source ON assets(source);
    CREATE INDEX IF NOT EXISTS idx_assets_snapshot ON assets(snapshot_of);

    CREATE TABLE IF NOT EXISTS render_cache (
        clip_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        svg_path TEXT NOT NULL,
        png_path TEXT,
        rendered_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (clip_id, content_hash)
    );

    CREATE TABLE IF NOT EXISTS runs (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        status TEXT NOT NULL,
        dirty_clips_json TEXT NOT NULL DEFAULT '[]',
        output_path TEXT,
        qc_json TEXT,
        started_at TEXT NOT NULL DEFAULT (datetime('now')),
        finished_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id, started_at);
    """
]


class Database:
    def __init__(self, path: str | Path, *, wal: bool = True) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.wal = wal
        self.migrate()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        try:
            if self.wal:
                conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def migrate(self) -> int:
        return migrate(self.connect)


def migrate(connect_factory) -> int:
    """Apply pending migrations and return the new schema version."""
    with connect_factory() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT DEFAULT (datetime('now')))"
        )
        current = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]
        for idx, sql in enumerate(MIGRATIONS, start=1):
            if idx <= current:
                continue
            conn.executescript(sql)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (idx,))
        return min(SCHEMA_VERSION, max(current, len(MIGRATIONS)))
