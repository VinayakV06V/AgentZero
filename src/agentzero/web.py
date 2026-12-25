"""The website's question server: English question in, SQL and rows out, as JSON.

`api/ask.py` runs this on Vercel, and `python -m agentzero web` runs the same code with the
pages in `web/` on your own computer. Visitors ask about the made-up sample shop, whose query runs
here, or about their own file, which stays in their browser: then only its table and column names
arrive, and only the SQL goes back.
"""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agentzero.agent import SYSTEM_PROMPT, SQLAgent, build_prompt, extract_sql
from agentzero.grader import QueryTimeout, fetch
from agentzero.llm import LLM, GeminiProvider, LLMError

ROOT = Path(__file__).resolve().parents[2]
SHOP = ROOT / "api" / "shop.sqlite"  # made by skill/agentzero/scripts/demo_db.py
MODEL = "gemini-3.5-flash-lite"  # with rules and sample rows: the setup that scored 47/60

MAX_QUESTION = 300  # characters
MAX_BODY = 100_000  # bytes: room for the names in a visitor's own file
# What a text column looks like, so that the SQL compares with 'Yes' and not with 1.
HINTS = {"yes/no": "'Yes' or 'No'", "y/n": "'Y' or 'N'", "true/false": "'true' or 'false'",
         "list": "can hold several values, like 'a, b': search with LIKE"}
MAX_TABLES, MAX_COLUMNS, MAX_NAME = 30, 250, 64
MAX_ROWS = 50
MAX_CELL = 200  # characters shown of one value

# Google's terms allow only paid keys for visitors from the EEA, Switzerland and the UK.
# They still get the sample questions, whose answers are saved in the page.
PAID_KEY_ONLY = frozenset([
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT",
    "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
    "IS", "LI", "NO", "CH", "GB",
])

TRY_SAMPLES = "The sample questions still work."


class Limiter:
    """At most `most` questions per visitor in `window_s` seconds.

    Vercel may run several copies of this program and each counts alone, so this is the
    second fence. The first is the rate limit rule in Vercel's firewall (docs/WEBSITE.md).
    """

    def __init__(self, most: int = 6, window_s: float = 60, clock=time.monotonic):
        self.most, self.window_s, self.clock = most, window_s, clock
        self.seen: dict[str, list[float]] = {}

    def allow(self, visitor: str) -> bool:
        now = self.clock()
        self.seen = {
            who: recent
            for who, times in self.seen.items()
            if (recent := [t for t in times if now - t < self.window_s])
        }
        times = self.seen.setdefault(visitor, [])
        if len(times) >= self.most:
            return False
        times.append(now)
        return True


def make_llm() -> LLM:
    """Gemini with short waits, because a visitor is watching. Repeated questions are cached."""
    provider = GeminiProvider(min_gap_s=0, tries=2, timeout_s=20, max_wait_s=5)
    return LLM(provider, MODEL, cache_dir=Path(tempfile.gettempdir()) / "agentzero-web")


def _cell(value):
    if isinstance(value, bytes):
        return "(binary)"
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)  # JSON has no infinity
    if isinstance(value, str) and len(value) > MAX_CELL:
        return value[:MAX_CELL] + "..."
    return value


def outline(tables) -> tuple[str, str]:
    """(CREATE TABLE text, example rows) for a visitor's own file.

    TypeError or ValueError if it looks wrong.

    Built here from checked parts, so a request cannot put its own instructions in the prompt's
    place for the schema, except as names.
    """
    def name(value) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("a name is missing")
        return " ".join(value.split())[:MAX_NAME].replace('"', '""')

    if not isinstance(tables, list) or not 0 < len(tables) <= MAX_TABLES:
        raise ValueError("wrong number of tables")
    creates, examples, total, alike = [], [], 0, {}
    for table in tables:
        if not isinstance(table, dict) or not isinstance(table.get("columns"), list):
            raise TypeError("a table has no columns")
        lines, names = [], []
        for column in table["columns"]:
            if not isinstance(column, dict):
                raise TypeError("a column is wrong")
            kind = re.sub(r"[^A-Za-z0-9(), ]", "", str(column.get("type") or "TEXT"))[:30]
            names.append(name(column.get("name")))
            line = f'  "{names[-1]}" {kind}' + (" PRIMARY KEY" if column.get("key") is True else "")
            ref = column.get("ref")
            if isinstance(ref, list) and len(ref) == 2 and all(isinstance(r, str) for r in ref):
                line += f' REFERENCES "{name(ref[0])}"("{name(ref[1])}")'
            lines.append(line)
            hint = HINTS.get(str(column.get("hint")))
            if kind.upper().startswith("DATE"):
                hint = "text like 2026-12-25"
            if hint:
                lines[-1] += f" /* {hint} */"
        total += len(lines)
        if not lines or total > MAX_COLUMNS:
            raise ValueError("wrong number of columns")
        table_name = name(table.get("name"))
        creates.append(f'CREATE TABLE "{table_name}" (\n' + ",\n".join(lines) + "\n);")
        alike.setdefault(tuple(names), []).append(f'"{table_name}"')
        rows = table.get("rows")
        if isinstance(rows, list) and rows:
            shown = [" | ".join(" ".join(str(v).split())[:30] for v in r)
                     for r in rows[:3] if isinstance(r, list)]
            examples.append("\n".join([f"{table_name}: {' | '.join(names)}", *shown]))
    creates += [f"/* {', '.join(same)} have the same columns: UNION ALL puts them together */"
                for same in alike.values() if len(same) > 1]
    return "\n\n".join(creates), "\n\n".join(examples)[:6000]


def write_sql(question, tables, llm: LLM) -> tuple[int, dict]:
    """(HTTP status, reply) for a visitor's own file: `sql` to run in their browser, or `error`."""
    question, problem = _question(question)
    if problem:
        return 400, {"error": problem}
    try:
        schema, examples = outline(tables)
    except (TypeError, ValueError):
        return 400, {"error": "The tables in this file could not be read. Try a simpler file."}
    try:
        reply = llm.ask(build_prompt(question, schema, samples=examples, rules=True),
                        system=SYSTEM_PROMPT)
    except LLMError as err:
        return _model_error(err)
    sql = extract_sql(reply)
    if not re.match(r"(select|with)\b", sql, re.IGNORECASE):
        return 200, {"sql": "", "error": "AgentZero wrote no SQL for this. Ask about something in "
                                         "your tables."}
    return 200, {"sql": sql}


def _question(question) -> tuple[str, str]:
    """(the question on one line, what is wrong with it or "")."""
    if not isinstance(question, str) or not question.strip():
        return "", "Please type a question first."
    question = " ".join(question.split())
    if len(question) > MAX_QUESTION:
        return "", f"Please keep the question under {MAX_QUESTION} characters."
    return question, ""


def _model_error(err: LLMError) -> tuple[int, dict]:
    print(f"model error: {err}", file=sys.stderr)  # for the owner's log, not the visitor
    if "used up" in str(err):
        return 503, {"error": f"Today's free questions are used up. {TRY_SAMPLES}"}
    return 503, {"error": f"The AI model is busy. Please try again soon. {TRY_SAMPLES}"}


def answer(question, llm: LLM, db_path: Path = SHOP) -> tuple[int, dict]:
    """(HTTP status, reply). A reply has `error`, or `sql`, `columns`, `rows` and `more`.

    When the SQL fails, the reply has both `sql` and `error`: never a made-up answer.
    """
    question, problem = _question(question)
    if problem:
        return 400, {"error": problem}
    try:
        sql = SQLAgent(llm, rules=True, samples=True).answer(question, db_path).sql
    except LLMError as err:
        return _model_error(err)
    try:
        columns, rows = fetch(db_path, sql, max_rows=MAX_ROWS + 1, max_length=100_000)
    except QueryTimeout:
        return 200, {"sql": sql, "error": "This query took too long, so it was stopped."}
    except (sqlite3.Error, sqlite3.Warning, MemoryError):
        return 200, {"sql": sql, "error": "This SQL did not run on the sample shop, so there is "
                                          "no answer. Try asking in another way."}
    if not columns:
        return 200, {"sql": "", "error": "AgentZero wrote no SQL for this. Try a question about "
                                         "the shop's customers, products or orders."}
    return 200, {
        "sql": sql,
        "columns": columns,
        "rows": [[_cell(v) for v in row] for row in rows[:MAX_ROWS]],
        "more": len(rows) > MAX_ROWS,
    }


LIMITER = Limiter()


class AskHandler(BaseHTTPRequestHandler):
    """POST /api/ask with {"question": "..."}. A GET only wakes the server up."""

    def do_GET(self):
        self.send_response(204)
        self.end_headers()

    def do_POST(self):
        status, reply = self._reply()
        body = json.dumps(reply, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _reply(self) -> tuple[int, dict]:
        # Read the body first, so that an early "no" does not cut the connection.
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= MAX_BODY:
            self.close_connection = True
            return 413, {"error": "That request is too big."}
        raw = self.rfile.read(size)
        if self.path.split("?")[0].rstrip("/") != "/api/ask":
            return 404, {"error": "Not found."}
        # Other websites cannot send this type from a visitor's browser without permission.
        if self.headers.get_content_type() != "application/json":
            return 415, {"error": "Please send JSON."}
        if self.headers.get("x-vercel-ip-country", "").upper() in PAID_KEY_ONLY:
            return 403, {"error": "Typing your own question is not available in your country "
                                  f"yet. {TRY_SAMPLES}"}
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return 400, {"error": "Please send JSON."}
        if not LIMITER.allow(self.headers.get("x-real-ip") or self.client_address[0]):
            return 429, {"error": f"That was a lot of questions. Please wait a minute. {TRY_SAMPLES}"}
        try:
            llm = make_llm()
        except LLMError as err:
            print(f"setup error: {err}", file=sys.stderr)
            return 503, {"error": f"The AI model is not connected yet. {TRY_SAMPLES}"}
        if "tables" in data:
            return write_sql(data.get("question"), data["tables"], llm)
        return answer(data.get("question"), llm)


class LocalHandler(AskHandler, SimpleHTTPRequestHandler):
    """The question server plus the files in web/, for your own computer."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def do_GET(self):
        if self.path == "/api/ask":
            AskHandler.do_GET(self)
        else:
            SimpleHTTPRequestHandler.do_GET(self)

    def end_headers(self):
        # Browsers must ask again for each file, or they mix old and new files after an update.
        if self.command == "GET":
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def guess_type(self, path):
        # Windows can name .js files text/plain, and browsers then refuse to run them.
        kind = {".js": "text/javascript", ".wasm": "application/wasm"}.get(Path(path).suffix)
        return kind or super().guess_type(path)


class LocalServer(ThreadingHTTPServer):
    # On Windows, reuse would let two servers share a port, and the older one could keep answering.
    allow_reuse_address = os.name != "nt"


def serve(port: int) -> None:
    if not os.getenv("GEMINI_API_KEY", "").strip():
        print("GEMINI_API_KEY is not set in .env, so only the sample questions will work.")
    try:
        server = LocalServer(("127.0.0.1", port), LocalHandler)
    except OSError:
        raise SystemExit(f"Port {port} is busy: another program, maybe an older AgentZero window, is "
                         "using it. Close that window and try again.") from None
    with server:
        print(f"AgentZero is running at http://localhost:{port} (press Ctrl+C to stop)")
        print(f"Showing the pages in {ROOT / 'web'}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("stopped")
