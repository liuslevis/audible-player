"""Tiny sqlite-backed status index: one row per mp3 under ``data_dir``.

Tracks processing status plus an (mtime, size) fingerprint so the watcher
can tell "already transcribed, unchanged" apart from "file was replaced,
needs re-ASR" without re-reading audio.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    relative_path TEXT PRIMARY KEY,
    status        TEXT NOT NULL DEFAULT 'pending',
    mtime         REAL,
    size          INTEGER,
    duration_sec  REAL,
    error         TEXT,
    updated_at    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


@dataclass
class FileRecord:
    relative_path: str
    status: str
    mtime: float | None
    size: int | None
    duration_sec: float | None
    error: str | None


class Store:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._lock = threading.RLock()
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _cursor(self):
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            finally:
                cur.close()

    def get(self, relative_path: str) -> FileRecord | None:
        with self._cursor() as cur:
            cur.execute(
                "SELECT relative_path, status, mtime, size, duration_sec, error "
                "FROM files WHERE relative_path = ?",
                (relative_path,),
            )
            row = cur.fetchone()
        return FileRecord(*row) if row else None

    def status_of(self, relative_path: str) -> str:
        record = self.get(relative_path)
        return record.status if record else "pending"

    def is_unchanged(self, relative_path: str, mtime: float, size: int) -> bool:
        record = self.get(relative_path)
        if record is None or record.status != "done":
            return False
        return record.mtime == mtime and record.size == size

    def upsert(
        self,
        relative_path: str,
        *,
        status: str,
        mtime: float | None = None,
        size: int | None = None,
        duration_sec: float | None = None,
        error: str | None = None,
    ) -> None:
        with self._cursor() as cur:
            cur.execute(
                """
                INSERT INTO files (relative_path, status, mtime, size, duration_sec, error, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(relative_path) DO UPDATE SET
                    status = excluded.status,
                    mtime = COALESCE(excluded.mtime, files.mtime),
                    size = COALESCE(excluded.size, files.size),
                    duration_sec = COALESCE(excluded.duration_sec, files.duration_sec),
                    error = excluded.error,
                    updated_at = excluded.updated_at
                """,
                (relative_path, status, mtime, size, duration_sec, error, time.time()),
            )

    def counts(self) -> dict[str, int]:
        with self._cursor() as cur:
            cur.execute("SELECT status, COUNT(*) FROM files GROUP BY status")
            rows = cur.fetchall()
        return {status: count for status, count in rows}

    def current_processing(self) -> str | None:
        with self._cursor() as cur:
            cur.execute(
                "SELECT relative_path FROM files WHERE status = 'processing' "
                "ORDER BY updated_at DESC LIMIT 1"
            )
            row = cur.fetchone()
        return row[0] if row else None

    def all_statuses(self) -> dict[str, str]:
        with self._cursor() as cur:
            cur.execute("SELECT relative_path, status FROM files")
            rows = cur.fetchall()
        return dict(rows)

    def all_durations(self) -> dict[str, float]:
        with self._cursor() as cur:
            cur.execute("SELECT relative_path, duration_sec FROM files WHERE duration_sec IS NOT NULL")
            rows = cur.fetchall()
        return dict(rows)

    def get_meta(self, key: str) -> str | None:
        with self._cursor() as cur:
            cur.execute("SELECT value FROM meta WHERE key = ?", (key,))
            row = cur.fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
