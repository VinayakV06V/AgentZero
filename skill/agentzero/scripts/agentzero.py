#!/usr/bin/env python3
"""AgentZero helper: answer questions about a SQLite database and remember what worked.

Plain Python 3.8+, no packages to install. Every command prints plain text.

    python agentzero.py schema   DB                     tables, columns, keys, sample rows
    python agentzero.py similar  DB "QUESTION"          solved questions like this one + notes
    python agentzero.py query    DB "SQL"               run SQL read-only (SELECT/WITH only)
    python agentzero.py remember DB "QUESTION" "SQL"    save a confirmed answer to memory
    python agentzero.py note     DB "TEXT"              save a fact about this database
    python agentzero.py memory   [DB]                   list what is remembered
    python agentzero.py forget   ID                     delete a remembered answer (or note: n12)
    python agentzero.py export   [FILE]                 save memory to one file to keep or move
    python agentzero.py import   FILE                   load a saved memory file (no duplicates)

Memory lives in ~/.agentzero/memory.sqlite (change it with --memory PATH). It is keyed by the
database's file name, so it keeps working if the file is moved.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

DEFAULT_MEMORY = Path.home() / ".agentzero" / "memory.sqlite"
DEFAULT_EXPORT = "agentzero-memory.json"
MEMORY_FORMAT = "agentzero-memory/1"
SAME_DB_BONUS = 2.0
MAX_CELL = 60
VIEW_SECONDS = 3.0  # a view can hide a slow query: stop sampling it after this long

# ---------------------------------------------------------------- read-only database access

# sqlite3 authorizer action codes that a read-only query needs. Everything else is denied.
_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_SELECT,
    31,  # SQLITE_FUNCTION (not exported by every Python version)
    33,  # SQLITE_RECURSIVE, for WITH RECURSIVE
}


# What may come before the first word of a query: spaces and SQL comments.
_LEADING = re.compile(r"(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/)*", re.DOTALL)
_READS = re.compile(r"(?:SELECT|WITH)\b", re.IGNORECASE)


class QueryError(Exception):
    pass


def open_readonly(db: str) -> sqlite3.Connection:
    path = Path(db).expanduser().resolve()
    if not path.is_file():
        raise QueryError(f"no database file at {path}")
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    conn.text_factory = lambda b: b.decode("utf-8", errors="replace")
    return conn


def run_query(db: str, sql: str, limit: int = 50, timeout: float = 10.0):
    """Run one SELECT/WITH statement read-only. Returns (columns, rows, more_rows_exist)."""
    if not _READS.match(sql, _LEADING.match(sql).end()):
        raise QueryError("only SELECT or WITH queries are allowed")
    conn = open_readonly(db)
    deadline = time.monotonic() + timeout

    def guard(action, *_):
        return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY

    conn.set_authorizer(guard)
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = conn.execute(sql)
        rows = cur.fetchmany(limit + 1)
        columns = [d[0] for d in cur.description or []]
    except sqlite3.OperationalError as err:
        if "interrupted" in str(err):
            raise QueryError(f"query took longer than {timeout:g}s and was stopped") from err
        raise QueryError(str(err)) from err
    except (sqlite3.DatabaseError, sqlite3.Warning) as err:
        raise QueryError(str(err)) from err
    finally:
        conn.close()
    return columns, rows[:limit], len(rows) > limit


def cell(value) -> str:
    text = "NULL" if value is None else str(value)
    text = text.replace("\n", " ")
    return text if len(text) <= MAX_CELL else text[: MAX_CELL - 3] + "..."


def format_table(columns, rows) -> str:
    cells = [[cell(v) for v in row] for row in rows]
    widths = [max([len(c)] + [len(r[i]) for r in cells]) for i, c in enumerate(columns)]
    lines = [" | ".join(c.ljust(w) for c, w in zip(columns, widths))]
    lines.append("-+-".join("-" * w for w in widths))
    lines += [" | ".join(v.ljust(w) for v, w in zip(r, widths)) for r in cells]
    return "\n".join(line.rstrip() for line in lines)


def _sample_rows(conn, quoted_name: str, samples: int) -> str:
    cur = conn.execute(f"SELECT * FROM {quoted_name} LIMIT {int(samples)}")
    table = format_table([d[0] for d in cur.description], cur.fetchall())
    return "  sample rows:\n" + "\n".join("    " + line for line in table.splitlines())


def _describe_table(conn, name: str, samples: int) -> list[str]:
    q = '"' + name.replace('"', '""') + '"'
    count = conn.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
    out = [f"\nTABLE {name}  ({count} rows)"]
    for _, column, typ, notnull, _, pk in conn.execute(f"PRAGMA table_info({q})"):
        flags = (" PRIMARY KEY" if pk else "") + (" NOT NULL" if notnull and not pk else "")
        out.append(f"  {column} {typ or 'ANY'}{flags}")
    for _, seq, parent, column, target, *_ in conn.execute(f"PRAGMA foreign_key_list({q})"):
        if target is None:  # "REFERENCES city" with no column means city's primary key
            p = '"' + parent.replace('"', '""') + '"'
            keys = sorted((r[5], r[1]) for r in conn.execute(f"PRAGMA table_info({p})") if r[5])
            target = keys[seq][1] if seq < len(keys) else "(primary key)"
        out.append(f"  FOREIGN KEY {column} -> {parent}.{target}")
    if samples and count:
        out.append(_sample_rows(conn, q, samples))
    return out


def _describe_view(conn, name: str, samples: int) -> list[str]:
    # No row count: counting a view can mean running a slow query.
    q = '"' + name.replace('"', '""') + '"'
    out = [f"\nVIEW {name}"]
    out += [f"  {r[1]} {r[2] or 'ANY'}" for r in conn.execute(f"PRAGMA table_info({q})")]
    if samples:
        deadline = time.monotonic() + VIEW_SECONDS
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        try:
            out.append(_sample_rows(conn, q, samples))
        except sqlite3.OperationalError as err:
            out.append(f"  sample rows: not shown ({err})")
        finally:
            conn.set_progress_handler(None, 0)
    return out


def describe_schema(db: str, samples: int = 3) -> str:
    conn = open_readonly(db)
    try:
        items = conn.execute(
            "SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view') "
            "AND name NOT LIKE 'sqlite_%' ORDER BY type, name").fetchall()
        views = sum(kind == "view" for kind, _ in items)
        out = [f"database: {Path(db).name}   tables: {len(items) - views}"
               + (f"   views: {views}" if views else "")]
        for kind, name in items:
            describe = _describe_table if kind == "table" else _describe_view
            try:
                out += describe(conn, name, samples)
            except sqlite3.Error as err:  # one broken view must not hide the other tables
                out.append(f"\n{kind.upper()} {name}  (cannot be read: {err})")
        return "\n".join(out)
    finally:
        conn.close()


# ---------------------------------------------------------------- memory

def db_key(db: str) -> str:
    return Path(db).name


def check_memory_file(path: Path) -> None:
    """Refuse a file that is not our memory, so we never add tables to the user's database."""
    if not path.exists() or path.stat().st_size == 0:
        return
    try:
        conn = open_readonly(str(path))
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        finally:
            conn.close()
    except sqlite3.DatabaseError as err:
        raise QueryError(f"{path} is not an AgentZero memory file ({err})") from err
    if tables and not {"solved", "notes"} <= tables:
        raise QueryError(f"{path} is not an AgentZero memory file")


def read_memory_export(path: Path) -> dict:
    """The contents of a file written by `export`."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise QueryError(f"cannot read memory file: {err}") from err
    if not isinstance(data, dict) or data.get("format") != MEMORY_FORMAT:
        raise QueryError(f"{path} is not an AgentZero memory file")
    return data


def _texts(items, *fields: str):
    """The entries of an imported list that have text in every field; damaged ones are skipped."""
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            values = [item.get(f) for f in fields]
            if all(isinstance(v, str) and v.strip() for v in values):
                yield (item, *(v.strip() for v in values))


class Memory:
    def __init__(self, path: Path = DEFAULT_MEMORY):
        self.path = Path(path).expanduser()
        check_memory_file(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.executescript(
            """CREATE TABLE IF NOT EXISTS solved (id INTEGER PRIMARY KEY, db TEXT, question TEXT,
                   sql TEXT, created TEXT);
               CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, db TEXT, text TEXT,
                   created TEXT);""")

    def _now(self) -> str:
        return datetime.now().isoformat(timespec="seconds")

    def remember(self, db: str, question: str, sql: str, created: str = "") -> int:
        """Save a confirmed answer. The same question on the same database is updated."""
        created = created or self._now()
        key, q = db_key(db), question.strip()
        row = self.conn.execute("SELECT id FROM solved WHERE db=? AND lower(question)=lower(?)",
                                (key, q)).fetchone()
        if row:
            self.conn.execute("UPDATE solved SET sql=?, created=? WHERE id=?",
                              (sql.strip(), created, row[0]))
            self.conn.commit()
            return row[0]
        cur = self.conn.execute("INSERT INTO solved (db, question, sql, created) VALUES (?,?,?,?)",
                                (key, q, sql.strip(), created))
        self.conn.commit()
        return cur.lastrowid

    def note(self, db: str, text: str) -> int:
        cur = self.conn.execute("INSERT INTO notes (db, text, created) VALUES (?,?,?)",
                                (db_key(db), text.strip(), self._now()))
        self.conn.commit()
        return cur.lastrowid

    def solved(self, db: str | None = None) -> list[tuple]:
        if db is None:
            return self.conn.execute("SELECT id, db, question, sql FROM solved ORDER BY id").fetchall()
        return self.conn.execute("SELECT id, db, question, sql FROM solved WHERE db=? ORDER BY id",
                                 (db_key(db),)).fetchall()

    def notes(self, db: str | None = None) -> list[tuple]:
        if db is None:
            return self.conn.execute("SELECT id, db, text FROM notes ORDER BY id").fetchall()
        return self.conn.execute("SELECT id, db, text FROM notes WHERE db=? ORDER BY id",
                                 (db_key(db),)).fetchall()

    def forget(self, ident: str) -> bool:
        table, num = ("notes", ident[1:]) if ident.lower().startswith("n") else ("solved", ident)
        if not num.isdigit():
            return False
        cur = self.conn.execute(f"DELETE FROM {table} WHERE id=?", (int(num),))
        self.conn.commit()
        return cur.rowcount > 0

    def export(self, out: Path) -> tuple[int, int]:
        """Write every solved question and note to one JSON file. Returns (solved, notes)."""
        rows = self.conn.execute("SELECT db, question, sql, created FROM solved ORDER BY id")
        solved = [{"db": key, "question": q, "sql": sql, "created": created}
                  for key, q, sql, created in rows]
        notes = [{"db": key, "text": text} for _, key, text in self.notes()]
        data = {"format": MEMORY_FORMAT, "exported": self._now(), "solved": solved,
                "notes": notes}
        out = Path(out).expanduser()
        if out.exists() and (not out.is_file() or out.stat().st_size):
            try:
                read_memory_export(out)
            except QueryError as err:
                raise QueryError(f"{out} already exists and is not an AgentZero memory file, "
                                 "so it was not touched. Choose another name.") from err
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return len(solved), len(notes)

    def load(self, src: Path) -> tuple[int, int]:
        """Merge a file from `export`. Returns (solved, notes) that were new or changed.

        When the file and the memory have different SQL for one question, the newer one wins,
        so loading an old file never undoes a correction.
        """
        data = read_memory_export(Path(src).expanduser())
        # files from version 1.1.0 have no date per answer: use the day the file was saved
        saved = data.get("exported") if isinstance(data.get("exported"), str) else ""
        new_solved = new_notes = 0
        for item, key, q, sql in _texts(data.get("solved"), "db", "question", "sql"):
            created = item.get("created") if isinstance(item.get("created"), str) else saved
            old = self.conn.execute(
                "SELECT sql, created FROM solved WHERE db=? AND lower(question)=lower(?)",
                (key, q)).fetchone()
            if old is None or (old[0] != sql and created >= (old[1] or "")):
                self.remember(key, q, sql, created)
                new_solved += 1
        for _, key, text in _texts(data.get("notes"), "db", "text"):
            if not self.conn.execute(
                    "SELECT 1 FROM notes WHERE db=? AND text=?", (key, text)).fetchone():
                self.note(key, text)
                new_notes += 1
        return new_solved, new_notes

    def similar(self, db: str, question: str, k: int = 3) -> list[tuple]:
        """The k remembered answers most like `question`; this database's answers rank higher."""
        items = self.solved()
        if not items:
            return []
        docs = [tokenize(q) for _, _, q, _ in items]
        query = tokenize(question)
        key = db_key(db)
        scored = []
        for item, score in zip(items, bm25(docs, query)):
            bonus = SAME_DB_BONUS if item[1] == key else 0.0
            if score > 0:
                scored.append((score + bonus, item))
        scored.sort(key=lambda s: (-s[0], s[1][0]))
        return [item for _, item in scored[:k]]


# ---------------------------------------------------------------- word matching (BM25)

_STOP_TEXT = """a all an and any are as ask at be by do does each find for from get give
    had has have how i if in into is it its list me of on or show that the their them there
    these this those to was what when where which who whose with you your"""
_STOP = frozenset(_STOP_TEXT.split())
_SYNONYMS = {"unique": "distinct", "different": "distinct", "number": "count", "many": "count",
             "total": "sum", "mean": "average", "avg": "average", "largest": "max",
             "biggest": "max", "highest": "max", "most": "max", "smallest": "min",
             "lowest": "min", "least": "min", "fewest": "min", "without": "not", "never": "not"}


def _stem(word: str) -> str:
    for suffix, repl, keep in (("ies", "y", 3), ("ing", "", 4), ("ed", "", 4), ("s", "", 3)):
        if word.endswith(suffix) and not word.endswith("ss") and len(word) - len(suffix) >= keep:
            return word[: -len(suffix)] + repl
    return word


def _words(text: str) -> list[str]:
    """Lower-case words in any language (category M = accents and vowel signs, as in Hindi)."""
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " "
                   for c in text).split()


def tokenize(text: str) -> list[str]:
    out = []
    for w in _words(text):
        if w not in _STOP:
            w = _SYNONYMS.get(w, w)
            out.append(_SYNONYMS.get(_stem(w), _stem(w)))
    return out


def bm25(docs: list[list[str]], query: list[str], k1: float = 1.5, b: float = 0.75):
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1.0
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for d in docs:
        tf, total = Counter(d), 0.0
        for t in set(query):
            if tf[t]:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                total += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append(total)
    return scores


# ---------------------------------------------------------------- commands

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agentzero.py", description=__doc__.splitlines()[0])
    p.add_argument("--memory", default=str(DEFAULT_MEMORY), help="memory file to use")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("schema")
    s.add_argument("db")
    s.add_argument("--samples", type=int, default=3)
    s = sub.add_parser("similar")
    s.add_argument("db")
    s.add_argument("question")
    s.add_argument("-k", type=int, default=3)
    s = sub.add_parser("query")
    s.add_argument("db")
    s.add_argument("sql")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--timeout", type=float, default=10.0)
    s = sub.add_parser("remember")
    s.add_argument("db")
    s.add_argument("question")
    s.add_argument("sql")
    s = sub.add_parser("note")
    s.add_argument("db")
    s.add_argument("text")
    s = sub.add_parser("memory")
    s.add_argument("db", nargs="?")
    s = sub.add_parser("forget")
    s.add_argument("id")
    s = sub.add_parser("export")
    s.add_argument("file", nargs="?", default=DEFAULT_EXPORT)
    s = sub.add_parser("import")
    s.add_argument("file")
    a = p.parse_args(argv)

    try:
        if a.cmd == "schema":
            print(describe_schema(a.db, a.samples))
        elif a.cmd == "query":
            columns, rows, more = run_query(a.db, a.sql, a.limit, a.timeout)
            print(format_table(columns, rows))
            print(f"\n{len(rows)} row(s)" + (f", more not shown (limit {a.limit})" if more else ""))
        elif a.cmd == "similar":
            mem = Memory(Path(a.memory))
            hits = mem.similar(a.db, a.question, a.k)
            if not hits:
                print("no similar solved questions yet")
            for ident, key, question, sql in hits:
                where = "" if key == db_key(a.db) else f"  (from {key}: copy the pattern only)"
                print(f"#{ident} Q: {question}{where}\n   SQL: {sql}")
            notes = mem.notes(a.db)
            if notes:
                print("\nnotes about this database:")
                for ident, _, text in notes:
                    print(f"  n{ident}: {text}")
        elif a.cmd == "remember":
            run_query(a.db, a.sql, limit=1)  # only remember SQL that runs
            ident = Memory(Path(a.memory)).remember(a.db, a.question, a.sql)
            print(f"remembered #{ident} for {db_key(a.db)}")
        elif a.cmd == "note":
            open_readonly(a.db).close()  # a mistyped path would file the note under a wrong name
            ident = Memory(Path(a.memory)).note(a.db, a.text)
            print(f"saved note n{ident} for {db_key(a.db)}")
        elif a.cmd == "memory":
            mem = Memory(Path(a.memory))
            solved, notes = mem.solved(a.db), mem.notes(a.db)
            print(f"{len(solved)} solved question(s), {len(notes)} note(s) in {mem.path}")
            for ident, key, question, sql in solved:
                print(f"#{ident} [{key}] {question}\n   {sql}")
            for ident, key, text in notes:
                print(f"n{ident} [{key}] {text}")
        elif a.cmd == "forget":
            ok = Memory(Path(a.memory)).forget(a.id)
            print(f"forgot {a.id}" if ok else f"nothing with id {a.id}")
            return 0 if ok else 1
        elif a.cmd == "export":
            solved, notes = Memory(Path(a.memory)).export(Path(a.file))
            print(f"saved {solved} solved question(s) and {notes} note(s) to {a.file}")
        elif a.cmd == "import":
            solved, notes = Memory(Path(a.memory)).load(Path(a.file))
            print(f"loaded {solved} new or changed solved question(s) and {notes} new note(s)")
    except (QueryError, sqlite3.Error, OSError) as err:
        print(f"error: {err}")
        return 1
    return 0


if __name__ == "__main__":
    # On Windows, output read by another program uses an old code page that has no Hindi, ₹ or
    # emoji, and printing them would crash. Always write UTF-8.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
