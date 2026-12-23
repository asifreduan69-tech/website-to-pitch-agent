"""Local SQLite store for pitches, crawled knowledge, approval statuses, and replies."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pitch_agent.models import PitchRecord


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class PitchStore:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pitches (
                    pitch_id   TEXT PRIMARY KEY,
                    slug       TEXT NOT NULL UNIQUE,
                    url        TEXT NOT NULL,
                    niche      TEXT NOT NULL,
                    status     TEXT NOT NULL,
                    reply      TEXT NOT NULL DEFAULT 'none',
                    data_json  TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def next_pitch_id(self) -> str:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM pitches").fetchone()
            return f"PITCH-{(row['cnt'] + 1):04d}"

    def save(self, record: PitchRecord) -> PitchRecord:
        record.updated_at = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO pitches (pitch_id, slug, url, niche, status, reply, data_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    pitch_id=excluded.pitch_id,
                    url=excluded.url,
                    niche=excluded.niche,
                    status=excluded.status,
                    reply=excluded.reply,
                    data_json=excluded.data_json,
                    updated_at=excluded.updated_at
                """,
                (
                    record.pitch_id,
                    record.slug,
                    record.url,
                    record.niche,
                    record.status,
                    record.reply_status,
                    record.model_dump_json(),
                    record.created_at,
                    record.updated_at,
                ),
            )
            self._conn.commit()
        return record

    def get_by_slug(self, slug: str) -> Optional[PitchRecord]:
        with self._lock:
            row = self._conn.execute("SELECT data_json FROM pitches WHERE slug = ?", (slug,)).fetchone()
        return PitchRecord.model_validate_json(row["data_json"]) if row else None

    def get_by_id(self, pitch_id: str) -> Optional[PitchRecord]:
        with self._lock:
            row = self._conn.execute("SELECT data_json FROM pitches WHERE pitch_id = ?", (pitch_id,)).fetchone()
        return PitchRecord.model_validate_json(row["data_json"]) if row else None

    def list_all(self) -> list[PitchRecord]:
        with self._lock:
            rows = self._conn.execute("SELECT data_json FROM pitches ORDER BY updated_at DESC").fetchall()
        return [PitchRecord.model_validate_json(r["data_json"]) for r in rows]
