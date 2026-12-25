"""The website's question server: English question in, SQL and rows out, as JSON.

`api/ask.py` runs this on Vercel, and `python -m agentzero web` runs the same code with the
pages in `web/` on your own computer. Visitors can only ask about the made-up sample shop.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agentzero.agent import SQLAgent
from agentzero.grader import QueryTimeout, fetch
from agentzero.llm import LLM, GeminiProvider, LLMError

ROOT = Path(__file__).resolve().parents[2]
SHOP = ROOT / "api" / "shop.sqlite"  # made by skill/agentzero/scripts/demo_db.py
MODEL = "gemini-3.5-flash-lite"  # with rules and sample rows: the setup that scored 47/60

MAX_QUESTION = 300  # characters
MAX_BODY = 4000  # bytes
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


def answer(question, llm: LLM, db_path: Path = SHOP) -> tuple[int, dict]:
    """(HTTP status, reply). A reply has `error`, or `sql`, `columns`, `rows` and `more`.

    When the SQL fails, the reply has both `sql` and `error`: never a made-up answer.
    """
    if not isinstance(question, str) or not question.strip():
        return 400, {"error": "Please type a question first."}
    question = " ".join(question.split())
    if len(question) > MAX_QUESTION:
        return 400, {"error": f"Please keep the question under {MAX_QUESTION} characters."}
    try:
        sql = SQLAgent(llm, rules=True, samples=True).answer(question, db_path).sql
    except LLMError as err:
        print(f"model error: {err}", file=sys.stderr)  # for the owner's log, not the visitor
        if "used up" in str(err):
            return 503, {"error": f"Today's free questions are used up. {TRY_SAMPLES}"}
        return 503, {"error": f"The AI model is busy. Please try again soon. {TRY_SAMPLES}"}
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
        return "text/javascript" if str(path).endswith(".js") else super().guess_type(path)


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
