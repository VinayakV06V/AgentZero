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

from agentzero.data import open_readonly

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
    column_order_only: bool = False  # wrong only because the columns are in another order

    @property
    def passed(self) -> bool:
        return self.status == PASS


class QueryTimeout(Exception):
    pass


# What a query may do: read tables, call functions, recurse (WITH RECURSIVE). A read-only
# connection is not enough: ATTACH and VACUUM INTO can still create new files.
_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
            sqlite3.SQLITE_RECURSIVE}


def _guard(action, *_):
    return sqlite3.SQLITE_OK if action in _ALLOWED else sqlite3.SQLITE_DENY


def run_query(db_path: Path, sql: str, timeout_s: float = 5.0) -> list[tuple]:
    """Run one query on a read-only connection and return all rows."""
    return fetch(db_path, sql, timeout_s)[1]


def fetch(
    db_path: Path, sql: str, timeout_s: float = 5.0,
    max_rows: int | None = None, max_length: int | None = None,
) -> tuple[list[str], list[tuple]]:
    """Run one query on a read-only connection: (column names, rows).

    Read-only means a bad query (DELETE, DROP...) can never change the database, and the
    guard refuses everything except reading. `max_rows` stops reading early, and `max_length`
    is the longest text or row in bytes, so that a strange query cannot fill the memory.
    """
    con = open_readonly(db_path)
    if max_length is not None:
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, max_length)
    con.set_authorizer(_guard)
    # some Spider databases hold names that are not valid UTF-8
    con.text_factory = lambda raw: raw.decode("utf-8", errors="replace")
    deadline = time.monotonic() + timeout_s
    # SQLite calls this every 10k steps; returning non-zero aborts the query.
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
    try:
        cur = con.execute(sql)
        rows = cur.fetchall() if max_rows is None else cur.fetchmany(max_rows)
        return [c[0] for c in cur.description or []], rows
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
_QUOTED = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*\"""")
_BRACKETS = re.compile(r"\([^()]*\)")


def is_ordered(sql: str) -> bool:
    """True if the whole query has an ORDER BY (one inside a subquery does not order the answer)."""
    sql, inner = _QUOTED.sub("x", sql), None
    while sql != inner:  # remove brackets from the inside out
        inner, sql = sql, _BRACKETS.sub(" ", sql)
    return bool(_ORDER_BY.search(sql))


def rows_match(expected: list[tuple], got: list[tuple], ordered: bool) -> bool:
    exp, act = _norm_rows(expected), _norm_rows(got)
    if ordered:
        return exp == act
    # Same rows, same number of times each, in any order.
    return Counter(map(repr, exp)) == Counter(map(repr, act))


def same_but_column_order(expected: list[tuple], got: list[tuple], ordered: bool) -> bool:
    """True if some reordering of the columns of `got` gives exactly the expected rows.

    Spider's official scoring ignores column order; ours is stricter and only reports this.
    """
    exp, act = _norm_rows(expected), _norm_rows(got)
    if not exp or len(exp) != len(act) or len(exp[0]) != len(act[0]):
        return False
    width = len(exp[0])

    def matches(order: list[int]) -> bool:
        """Do the chosen columns of `act` agree with the first len(order) columns of `exp`?"""
        left = [row[: len(order)] for row in exp]
        right = [tuple(row[c] for c in order) for row in act]
        if ordered:
            return left == right
        return Counter(map(repr, left)) == Counter(map(repr, right))

    def search(order: list[int]) -> bool:
        if len(order) == width:
            return True
        return any(
            matches([*order, c]) and search([*order, c]) for c in range(width) if c not in order
        )

    return search([])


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

    ordered = is_ordered(gold_sql)
    if rows_match(expected, got, ordered):
        return Grade(PASS)

    detail = f"expected {len(expected)} row(s), got {len(got)}"
    if ordered and len(expected) == len(got) and rows_match(expected, got, ordered=False):
        detail = "right rows, wrong order"
    column_order_only = same_but_column_order(expected, got, ordered)
    if column_order_only:
        detail = "right data, columns in a different order"
    return Grade(
        WRONG_ROWS,
        detail,
        expected_sample=expected[:SAMPLE_ROWS],
        got_sample=got[:SAMPLE_ROWS],
        column_order_only=column_order_only,
    )
