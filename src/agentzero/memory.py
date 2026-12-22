"""Experience memory: training questions the agent has practised, with their correct SQL.

When a new question comes in, the agent is shown the most similar questions it has
seen before and the SQL that answers them (a worked example teaches a small model more
than an abstract rule). Questions it once got wrong are kept too: those are the
mistakes it has now seen the fix for.

Only training questions go in. Test questions never do, so a better test score means
the agent learned from practice, not that it saw the answers.

Stored in data/memory.db so the memory grows run after run.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from agentzero.evaluate import QuestionResult
from agentzero.retrieve import BM25

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiences (
    id         TEXT PRIMARY KEY,   -- the training question id, e.g. "world_1-0043"
    db_id      TEXT NOT NULL,
    question   TEXT NOT NULL,
    gold_sql   TEXT NOT NULL,      -- the correct SQL (the feedback from practice)
    agent_sql  TEXT NOT NULL,      -- what the agent wrote the last time it tried
    passed     INTEGER NOT NULL,   -- 1 if it got it right that time
    attempts   INTEGER NOT NULL DEFAULT 1,
    updated    TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class Experience:
    id: str
    db_id: str
    question: str
    gold_sql: str
    agent_sql: str
    passed: bool
    attempts: int = 1


class ExperienceStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path)
        try:
            with con:
                yield con
        finally:
            con.close()

    def remember(self, result: QuestionResult) -> bool:
        """Add or update one practised question. Returns True if it was new."""
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as con:
            known = con.execute("SELECT 1 FROM experiences WHERE id = ?", (result.id,)).fetchone()
            if known:
                con.execute(
                    "UPDATE experiences SET agent_sql = ?, passed = ?, attempts = attempts + 1, "
                    "updated = ? WHERE id = ?",
                    (result.agent_sql, int(result.passed), now, result.id),
                )
                return False
            con.execute(
                "INSERT INTO experiences (id, db_id, question, gold_sql, agent_sql, passed, updated)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (result.id, result.db_id, result.question, result.gold_sql, result.agent_sql,
                 int(result.passed), now),
            )
            return True

    def all(self) -> list[Experience]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, db_id, question, gold_sql, agent_sql, passed, attempts "
                "FROM experiences ORDER BY id"
            ).fetchall()
        return [Experience(i, db, q, g, a, bool(p), n) for i, db, q, g, a, p, n in rows]

    def clear(self) -> int:
        with self._connect() as con:
            return con.execute("DELETE FROM experiences").rowcount

    def __len__(self) -> int:
        with self._connect() as con:
            return con.execute("SELECT COUNT(*) FROM experiences").fetchone()[0]


class ExampleRetriever(BM25):
    """Finds the remembered questions most like a new one; same database counts extra."""

    SAME_DB_BONUS = 2.0

    def __init__(self, experiences: list[Experience]):
        self.experiences = list(experiences)
        super().__init__([e.question for e in self.experiences])

    def top(self, question: str, db_id: str, k: int = 3, exclude: str = "") -> list[Experience]:
        scored = []
        for i, exp in enumerate(self.experiences):
            if exp.id == exclude:  # never show a question its own answer
                continue
            s = self.score(question, i)
            if s <= 0:
                continue
            if exp.db_id == db_id:
                s += self.SAME_DB_BONUS
            scored.append((s, i))
        scored.sort(key=lambda si: (-si[0], si[1]))
        return [self.experiences[i] for _, i in scored[:k]]
