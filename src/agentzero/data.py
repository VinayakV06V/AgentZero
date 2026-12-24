"""Load Spider text-to-SQL questions and split them into train and test sets.

Spider (https://yale-lily.github.io/spider) gives English questions, the correct SQL
for each, and a small SQLite database per topic. We use a handful of its databases.

Layout on disk after `python -m agentzero data`:

    data/spider/validation.json                    all questions (Spider dev set)
    data/spider/database/<db_id>/<db_id>.sqlite    one file per database
"""

from __future__ import annotations

import json
import random
import re
import sqlite3
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

# Public mirror of Spider with one .sqlite file per database.
SPIDER_BASE_URL = "https://huggingface.co/datasets/prem-research/spider/resolve/main"

# Ten databases from the Spider dev set, on different topics.
# The first five are small and easy (the baseline model scored 27/30 on them alone);
# the second five have more tables and need joins, grouping and nested queries,
# so there is room for the agent to learn.
EASY_DB_IDS = (
    "concert_singer",
    "pets_1",
    "car_1",
    "employee_hire_evaluation",
    "orchestra",
)
HARD_DB_IDS = (
    "world_1",
    "dog_kennels",
    "student_transcripts_tracking",
    "wta_1",
    "flight_2",
)
DEFAULT_DB_IDS = EASY_DB_IDS + HARD_DB_IDS

QUESTIONS_FILE = "validation.json"


@dataclass(frozen=True)
class Example:
    """One question the agent must answer."""

    id: str  # stable id, e.g. "concert_singer-0003"
    db_id: str  # which database it is about
    question: str  # the English question
    gold_sql: str  # the correct SQL answer
    db_path: Path  # the SQLite file to run SQL against


def spider_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "spider"


def db_file(data_dir: Path, db_id: str) -> Path:
    return spider_dir(data_dir) / "database" / db_id / f"{db_id}.sqlite"


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as resp, open(tmp, "wb") as out:
        out.write(resp.read())
    tmp.replace(dest)  # only a complete file gets the real name


def download_spider(
    data_dir: Path,
    db_ids: tuple[str, ...] = DEFAULT_DB_IDS,
    base_url: str = SPIDER_BASE_URL,
) -> list[Path]:
    """Download the questions file and each database. Files already present are skipped."""
    wanted = {spider_dir(data_dir) / QUESTIONS_FILE: f"{base_url}/{QUESTIONS_FILE}"}
    for db_id in db_ids:
        wanted[db_file(data_dir, db_id)] = f"{base_url}/database/{db_id}/{db_id}.sqlite"

    fetched = []
    for dest, url in wanted.items():
        if not dest.exists():
            _download(url, dest)
            fetched.append(dest)
    return fetched


def load_examples(data_dir: Path, db_ids: tuple[str, ...] = DEFAULT_DB_IDS) -> list[Example]:
    """Read every question that belongs to one of `db_ids`, in file order."""
    path = spider_dir(data_dir) / QUESTIONS_FILE
    records = json.loads(path.read_text(encoding="utf-8"))

    counters: dict[str, int] = defaultdict(int)
    examples = []
    for rec in records:
        db_id = rec["db_id"]
        if db_id not in db_ids:
            continue
        n = counters[db_id]
        counters[db_id] += 1
        examples.append(
            Example(
                id=f"{db_id}-{n:04d}",
                db_id=db_id,
                question=rec["question"].strip(),
                gold_sql=rec["query"].strip(),
                db_path=db_file(data_dir, db_id),
            )
        )
    return examples


def split_examples(
    examples: list[Example],
    per_db: int = 20,
    test_fraction: float = 0.3,
    seed: int = 42,
) -> tuple[list[Example], list[Example]]:
    """Pick up to `per_db` questions from each database and split them into train and test.

    The split is stratified (every database appears in both sets) and deterministic:
    the same seed always gives the same split, so scores are comparable between runs.
    Each database is shuffled with its own seed, so adding a database never changes
    which questions another database puts in train or test.
    """
    by_db: dict[str, list[Example]] = defaultdict(list)
    for ex in examples:
        by_db[ex.db_id].append(ex)

    train, test = [], []
    for db_id in sorted(by_db):
        group = sorted(by_db[db_id], key=lambda e: e.id)
        random.Random(f"{seed}-{db_id}").shuffle(group)
        group = group[:per_db]
        n_test = max(1, round(len(group) * test_fraction)) if len(group) > 1 else 0
        test.extend(group[:n_test])
        train.extend(group[n_test:])
    return train, test


def without_repeats(items: list, test: list[Example]) -> list:
    """Leave out the items whose database and correct SQL are the same as a test question's.

    Spider asks many questions twice in different words, with the same SQL. If one is in
    train and the other in test, showing the first gives away the answer to the second.
    Works on anything with `db_id` and `gold_sql` (questions and remembered experiences).
    """

    def key(item):
        return item.db_id, re.sub(r"[\s;]+", "", item.gold_sql).lower()

    answers = {key(ex) for ex in test}
    return [item for item in items if key(item) not in answers]


def open_readonly(db_path: Path) -> sqlite3.Connection:
    """Open a database that cannot be changed. as_uri() escapes %, # and ? in the path."""
    return sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)


def get_schema(db_path: Path) -> str:
    """Return the CREATE TABLE statements of a database: the table layout the agent sees."""
    con = open_readonly(db_path)
    try:
        rows = con.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND sql IS NOT NULL "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    finally:
        con.close()
    return "\n\n".join(r[0].strip() + ";" for r in rows)


MAX_SAMPLE_CHARS = 4000  # about 2,000 tokens at most: a local model reads 4,096 in total


def _short(value, width: int = 30) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return "(binary)"
    text = " ".join(str(value).split())
    return text if len(text) <= width else text[: width - 3] + "..."


def get_sample_rows(db_path: Path, rows: int = 3, max_chars: int = MAX_SAMPLE_CHARS) -> str:
    """The first rows of every table, so the agent sees what the values look like.

    If that is too long, every table gets fewer rows. "" if not even one row each fits.
    """
    con = open_readonly(db_path)
    con.text_factory = lambda raw: raw.decode("utf-8", errors="replace")
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql IS NOT NULL "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        found = []
        for table in tables:
            quoted = table.replace('"', '""')
            cur = con.execute(f'SELECT * FROM "{quoted}" LIMIT {int(rows)}')
            found.append((table, [c[0] for c in cur.description], cur.fetchall()))
    finally:
        con.close()
    for n in range(rows, 0, -1):
        text = "\n\n".join(
            "\n".join([f"{table}: {' | '.join(columns)}",
                       *(" | ".join(map(_short, row)) for row in sample[:n])])
            for table, columns, sample in found
        )
        if len(text) <= max_chars:
            return text
    return ""
