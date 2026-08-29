"""SQLite persistence.

Two jobs: keep a history of every observation so trend growth can be measured
day over day, and remember what has already been surfaced so the digest does
not repeat the same product every morning.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator

from .models import Opportunity, TrendSignal

SCHEMA = """
CREATE TABLE IF NOT EXISTS trend_history (
    id           INTEGER PRIMARY KEY,
    term         TEXT NOT NULL,
    platform     TEXT NOT NULL,
    observed_on  TEXT NOT NULL,
    rank         INTEGER,
    views        INTEGER,
    posts        INTEGER,
    region       TEXT,
    UNIQUE (term, platform, observed_on, region)
);

CREATE TABLE IF NOT EXISTS suggestions (
    id            INTEGER PRIMARY KEY,
    term          TEXT NOT NULL,
    suggested_on  TEXT NOT NULL,
    score         REAL,
    margin_pct    REAL,
    payload       TEXT,
    UNIQUE (term, suggested_on)
);

CREATE TABLE IF NOT EXISTS decisions (
    term       TEXT PRIMARY KEY,
    status     TEXT NOT NULL,          -- ordered | rejected | watching
    note       TEXT,
    updated_on TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_trend_term ON trend_history (term, observed_on);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- trend history -------------------------------------------------

    def record_trends(self, signals: list[TrendSignal]) -> None:
        rows = [
            (s.term, s.platform, s.observed_on.isoformat(), s.rank,
             s.views, s.posts, s.region)
            for s in signals
        ]
        with self._conn() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO trend_history "
                "(term, platform, observed_on, rank, views, posts, region) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    def previous_views(self, term: str, platform: str, before: date,
                       window_days: int = 7) -> int | None:
        """Most recent view count for a term inside the preceding window."""
        floor = (before - timedelta(days=window_days)).isoformat()
        with self._conn() as conn:
            row = conn.execute(
                "SELECT views FROM trend_history "
                "WHERE term = ? AND platform = ? AND observed_on < ? "
                "AND observed_on >= ? AND views IS NOT NULL "
                "ORDER BY observed_on DESC LIMIT 1",
                (term, platform, before.isoformat(), floor),
            ).fetchone()
        return row["views"] if row else None

    # ---- suggestions and decisions -------------------------------------

    def record_suggestions(self, opps: list[Opportunity], on: date) -> None:
        with self._conn() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO suggestions "
                "(term, suggested_on, score, margin_pct, payload) VALUES (?, ?, ?, ?, ?)",
                [
                    (o.term, on.isoformat(), o.score, o.margin_pct,
                     json.dumps(o.to_row()))
                    for o in opps
                ],
            )

    def recently_suggested(self, since: date) -> set[str]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT term FROM suggestions WHERE suggested_on >= ?",
                (since.isoformat(),),
            ).fetchall()
        return {r["term"] for r in rows}

    def set_decision(self, term: str, status: str, note: str = "") -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO decisions (term, status, note, updated_on) "
                "VALUES (?, ?, ?, ?)",
                (term, status, note, date.today().isoformat()),
            )

    def decisions(self, status: str | None = None) -> dict[str, str]:
        sql = "SELECT term, status FROM decisions"
        args: tuple = ()
        if status:
            sql += " WHERE status = ?"
            args = (status,)
        with self._conn() as conn:
            return {r["term"]: r["status"] for r in conn.execute(sql, args)}

    def history(self, limit: int = 50) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT term, suggested_on, score, margin_pct, payload "
                "FROM suggestions ORDER BY suggested_on DESC, score DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
