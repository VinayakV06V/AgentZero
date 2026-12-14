"""The grader: decide automatically whether the agent's SQL is right.

We run the agent's query and the correct query on the same database and compare
the rows they return (execution accuracy). A different query that returns the same
rows still passes: what matters is the answer, not the wording.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

PASS = "pass"
WRONG_ROWS = "wrong_rows"
SQL_ERROR = "sql_error"
TIMEOUT = "timeout"
EMPTY = "empty"  # the agent produced no SQL at all

SAMPLE_ROWS = 5  # how many rows we keep from each side when they differ


@dataclass
class Grade:
    status: str
    detail: str = ""
    expected_sample: list[tuple] = field(default_factory=list)
    got_sample: list[tuple] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == PASS


class QueryTimeout(Exception):
    pass


def run_query(db_path: Path, sql: str, timeout_s: float = 5.0) -> list[tuple]:
    """Run one query on a read-only connection and return all rows.

    Read-only means a bad query (DELETE, DROP...) can never change the database.
    """
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    deadline = time.monotonic() + timeout_s
    # SQLite calls this every 10k steps; returning non-zero aborts the query.
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
    try:
        return con.execute(sql).fetchall()
    except sqlite3.OperationalError as err:
        if "interrupted" in str(err).lower():
            raise QueryTimeout(f"query ran longer than {timeout_s:g}s") from err
        raise
    finally:
        con.close()


def _norm_value(v):
    if isinstance(v, float):
        v = round(v, 6)
        if v.is_integer():
            return int(v)  # 2.0 and 2 are the same answer
        return v
    if isinstance(v, bytes):
        return v.hex()
    return v


def _norm_rows(rows: list[tuple]) -> list[tuple]:
    return [tuple(_norm_value(v) for v in row) for row in rows]


_ORDER_BY = re.compile(r"\border\s+by\b", re.IGNORECASE)


def rows_match(expected: list[tuple], got: list[tuple], ordered: bool) -> bool:
    exp, act = _norm_rows(expected), _norm_rows(got)
    if ordered:
        return exp == act
    # Same rows, same number of times each, in any order.
    return Counter(map(repr, exp)) == Counter(map(repr, act))


def grade(pred_sql: str, gold_sql: str, db_path: Path, timeout_s: float = 5.0) -> Grade:
    if not pred_sql.strip():
        return Grade(EMPTY, "the agent returned no SQL")

    # The correct query should always work; if it does not, that is a data problem.
    expected = run_query(db_path, gold_sql, timeout_s)

    try:
        got = run_query(db_path, pred_sql, timeout_s)
    except QueryTimeout as err:
        return Grade(TIMEOUT, str(err))
    except sqlite3.Error as err:
        return Grade(SQL_ERROR, f"{type(err).__name__}: {err}")

    ordered = bool(_ORDER_BY.search(gold_sql))
    if rows_match(expected, got, ordered):
        return Grade(PASS)

    detail = f"expected {len(expected)} row(s), got {len(got)}"
    if ordered and len(expected) == len(got) and rows_match(expected, got, ordered=False):
        detail = "right rows, wrong order"
    return Grade(
        WRONG_ROWS,
        detail,
        expected_sample=expected[:SAMPLE_ROWS],
        got_sample=got[:SAMPLE_ROWS],
    )
