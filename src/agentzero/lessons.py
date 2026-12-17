"""The lessons table: short "WHEN <situation> DO <fix>" rules the agent wrote for itself.

Stored in a small SQLite file (data/lessons.db by default) so lessons survive between
runs and can be inspected with any SQLite viewer or `python -m agentzero lessons`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS lessons (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    when_text  TEXT NOT NULL,      -- the situation, e.g. "the question asks how many different X"
    do_text    TEXT NOT NULL,      -- the fix, e.g. "use COUNT(DISTINCT X)"
    source_id  TEXT NOT NULL,      -- the training question it was learned from
    db_id      TEXT NOT NULL,      -- that question's database
    failure    TEXT NOT NULL,      -- how the agent failed there: wrong_rows, sql_error, ...
    created    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'new',  -- new, verified (fixes its question) or rejected
    UNIQUE (when_text, do_text)
)
"""


NEW, VERIFIED, REJECTED = "new", "verified", "rejected"


@dataclass(frozen=True)
class Lesson:
    when: str
    do: str
    source_id: str
    db_id: str
    failure: str
    id: int | None = None
    created: str = ""
    status: str = NEW

    def as_text(self) -> str:
        """How the lesson is shown to the agent in its prompt."""
        return f"WHEN {self.when} DO {self.do}"


def _key(text: str) -> str:
    """Normalize text so near-identical lessons (case, spacing, final dot) count as one."""
    return " ".join(text.lower().split()).rstrip(".")


class LessonStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute(SCHEMA)
            columns = {row[1] for row in con.execute("PRAGMA table_info(lessons)")}
            if "status" not in columns:  # lessons.db made before lessons had a status
                con.execute("ALTER TABLE lessons ADD COLUMN status TEXT NOT NULL DEFAULT 'new'")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open, commit on success, and always close (Windows keeps open files locked)."""
        con = sqlite3.connect(self.path)
        try:
            with con:
                yield con
        finally:
            con.close()

    def add(self, lesson: Lesson) -> bool:
        """Save a lesson. Returns False (and saves nothing) if the same lesson already exists.

        The text is stored as written (SQL keywords keep their case); "the same" ignores
        case, spacing and a final dot.
        """
        when, do = lesson.when.strip(), lesson.do.strip()
        if not _key(when) or not _key(do):
            return False
        key = (_key(when), _key(do))
        created = lesson.created or datetime.now().isoformat(timespec="seconds")
        with self._connect() as con:
            existing = con.execute("SELECT when_text, do_text FROM lessons").fetchall()
            if any((_key(w), _key(d)) == key for w, d in existing):
                return False
            cur = con.execute(
                "INSERT OR IGNORE INTO lessons "
                "(when_text, do_text, source_id, db_id, failure, created) VALUES (?, ?, ?, ?, ?, ?)",
                (when, do, lesson.source_id, lesson.db_id, lesson.failure, created),
            )
            return cur.rowcount == 1

    def all(self, status: str | None = None) -> list[Lesson]:
        """Every lesson, or only those with the given status."""
        sql = "SELECT id, when_text, do_text, source_id, db_id, failure, created, status FROM lessons"
        args: tuple = ()
        if status:
            sql += " WHERE status = ?"
            args = (status,)
        with self._connect() as con:
            rows = con.execute(sql + " ORDER BY id", args).fetchall()
        return [
            Lesson(when=w, do=d, source_id=s, db_id=db, failure=f, id=i, created=c, status=st)
            for i, w, d, s, db, f, c, st in rows
        ]

    def set_status(self, lesson_id: int, status: str) -> None:
        if status not in (NEW, VERIFIED, REJECTED):
            raise ValueError(f"unknown lesson status: {status}")
        with self._connect() as con:
            con.execute("UPDATE lessons SET status = ? WHERE id = ?", (status, lesson_id))

    def counts(self) -> dict[str, int]:
        """How many lessons have each status."""
        with self._connect() as con:
            rows = con.execute("SELECT status, COUNT(*) FROM lessons GROUP BY status").fetchall()
        return {NEW: 0, VERIFIED: 0, REJECTED: 0, **dict(rows)}

    def sources(self) -> set[str]:
        """Question ids that already have a lesson (so reflecting twice doesn't repeat work)."""
        with self._connect() as con:
            return {row[0] for row in con.execute("SELECT DISTINCT source_id FROM lessons")}

    def clear(self) -> int:
        with self._connect() as con:
            return con.execute("DELETE FROM lessons").rowcount

    def __len__(self) -> int:
        with self._connect() as con:
            return con.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
