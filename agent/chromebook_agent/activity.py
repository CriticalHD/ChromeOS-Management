"""Activity log: sites visited, apps launched, policy violations.

Events are pushed from the Chrome extension over HTTP and stored in SQLite.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

EventKind = Literal["visit", "app_launch", "extension_install", "policy_block", "shell_command"]


@dataclass
class ActivityEvent:
    ts: float
    kind: EventKind
    title: str
    detail: str = ""


class ActivityStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT ''
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC)")

    def record(self, event: ActivityEvent) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO events(ts, kind, title, detail) VALUES (?, ?, ?, ?)",
                (event.ts, event.kind, event.title, event.detail),
            )

    def record_many(self, events: list[ActivityEvent]) -> int:
        if not events:
            return 0
        with self._conn() as conn:
            conn.executemany(
                "INSERT INTO events(ts, kind, title, detail) VALUES (?, ?, ?, ?)",
                [(e.ts, e.kind, e.title, e.detail) for e in events],
            )
        return len(events)

    def recent(self, limit: int = 200, since: float | None = None) -> list[ActivityEvent]:
        limit = max(1, min(limit, 5000))
        with self._conn() as conn:
            if since is None:
                rows = conn.execute(
                    "SELECT ts, kind, title, detail FROM events ORDER BY ts DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT ts, kind, title, detail FROM events "
                    "WHERE ts >= ? ORDER BY ts DESC LIMIT ?",
                    (since, limit),
                ).fetchall()
        return [
            ActivityEvent(ts=r["ts"], kind=r["kind"], title=r["title"], detail=r["detail"])
            for r in rows
        ]

    def clear(self) -> int:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM events")
            return cur.rowcount or 0


def now_ts() -> float:
    return time.time()
