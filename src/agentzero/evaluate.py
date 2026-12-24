"""Run the agent on a set of questions, grade every answer and save the results.

One run = one folder in `runs/`:

    runs/2026-12-14_183015_test/results.json   every question, the agent's SQL and its grade

The score on the test questions before any learning is the baseline. Later runs
(with lessons) are compared against it to draw the learning curve.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from agentzero.data import Example
from agentzero.grader import PASS, WRONG_ROWS, QueryTimeout, grade
from agentzero.llm import LLMError

LLM_ERROR = "llm_error"  # the model call itself failed, so there is no SQL to grade
GOLD_ERROR = "gold_error"  # the correct SQL did not run: a data problem, not the agent's


@dataclass
class QuestionResult:
    """What happened on one question."""

    id: str
    db_id: str
    question: str
    gold_sql: str
    agent_sql: str
    status: str  # "pass", "wrong_rows", "sql_error", "timeout", "empty", "llm_error", "gold_error"
    detail: str = ""
    seconds: float = 0.0
    lessons_used: list[str] = field(default_factory=list)  # lessons shown in the prompt
    examples_used: list[str] = field(default_factory=list)  # ids of worked examples shown
    first_sql: str = ""  # the query before self-repair, "" if nothing was repaired
    repairs: int = 0  # how many times the agent was asked to fix its query
    column_order_only: bool = False  # right data, only the columns are in another order

    @property
    def passed(self) -> bool:
        return self.status == "pass"


def run_eval(
    agent,
    examples: list[Example],
    lessons: list[str] | None = None,
    on_result: Callable[[int, QuestionResult], None] | None = None,
    pick_lessons: Callable[[Example], list[str]] | None = None,
    pick_examples: Callable[[Example], list] | None = None,
) -> list[QuestionResult]:
    """Ask the agent every question and grade each answer. `on_result` is called after each one.

    `lessons` are shown with every question; `pick_lessons` chooses them per question instead.
    `pick_examples` chooses worked examples (objects with id, question, gold_sql) per question.
    """
    results = []
    for i, ex in enumerate(examples, start=1):
        start = time.perf_counter()
        sql, first_sql, repairs, column_order_only = "", "", 0, False
        if pick_lessons:
            lessons = pick_lessons(ex)
        shown = pick_examples(ex) if pick_examples else []
        try:
            if shown:
                pairs = [(e.question, e.gold_sql) for e in shown]
                answer = agent.answer(ex.question, ex.db_path, lessons, pairs)
            else:
                answer = agent.answer(ex.question, ex.db_path, lessons)
            sql, first_sql, repairs = answer.sql, answer.first_sql, answer.repairs
            g = grade(sql, ex.gold_sql, ex.db_path)
            status, detail, column_order_only = g.status, g.detail, g.column_order_only
        except LLMError as err:
            status, detail = LLM_ERROR, str(err)
        except (sqlite3.Error, QueryTimeout) as err:  # one bad question must not lose the run
            status, detail = GOLD_ERROR, str(err)
        result = QuestionResult(
            id=ex.id,
            db_id=ex.db_id,
            question=ex.question,
            gold_sql=ex.gold_sql,
            agent_sql=sql,
            status=status,
            detail=detail,
            seconds=round(time.perf_counter() - start, 2),
            lessons_used=list(lessons or []),
            examples_used=[e.id for e in shown],
            first_sql=first_sql,
            repairs=repairs,
            column_order_only=column_order_only,
        )
        results.append(result)
        if on_result:
            on_result(i, result)
    return results


def summarize(results: list[QuestionResult]) -> dict:
    """Score overall, per database, and how many failures of each kind."""
    total = len(results)
    passed = sum(r.passed for r in results)
    by_db: dict[str, dict[str, int]] = {}
    for r in results:
        row = by_db.setdefault(r.db_id, {"passed": 0, "total": 0})
        row["total"] += 1
        row["passed"] += r.passed
    failures = Counter(r.status for r in results if not r.passed)
    return {
        "total": total,
        "passed": passed,
        "score": round(passed / total, 4) if total else 0.0,
        "passed_any_column_order": passed + sum(r.column_order_only for r in results),
        "by_db": dict(sorted(by_db.items())),
        "failures": dict(failures.most_common()),
    }


def format_repairs(results: list[QuestionResult]) -> str:
    """What self-repair changed. Only failed queries are repaired, so each fix is a pure gain."""
    tried = [r for r in results if r.repairs]
    runs_now = sum(r.status in (PASS, WRONG_ROWS) for r in tried)
    fixed = sum(r.passed for r in tried)
    passed, total = sum(r.passed for r in results), len(results)
    return (
        f"self-repair: {len(tried)} failed quer{'y' if len(tried) == 1 else 'ies'}, "
        f"{runs_now} run now, {fixed} of those right\n"
        f"score without repair: {passed - fixed}/{total}   with repair: {passed}/{total}"
    )


def save_run(
    results: list[QuestionResult],
    runs_dir: Path,
    split: str,
    info: dict | None = None,
    now: datetime | None = None,
    tag: str = "",
) -> Path:
    """Write runs/<date_time>_<split>[_<tag>]/results.json and return the run folder."""
    now = now or datetime.now()
    name = f"{now:%Y-%m-%d_%H%M%S}_{split}" + (f"_{tag}" if tag else "")
    run_dir = Path(runs_dir) / name
    suffix = 1
    while run_dir.exists():  # two runs in the same second: keep both
        suffix += 1
        run_dir = Path(runs_dir) / f"{name}_{suffix}"
    run_dir.mkdir(parents=True)
    payload = {
        "created": now.isoformat(timespec="seconds"),
        "split": split,
        **(info or {}),
        "summary": summarize(results),
        "results": [asdict(r) for r in results],
    }
    (run_dir / "results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return run_dir


def format_summary(summary: dict) -> str:
    """The summary as a few readable lines."""
    lines = [
        f"score: {summary['passed']}/{summary['total']} ({summary['score']:.0%})",
        (f"if column order is ignored, as Spider does: "
         f"{summary['passed_any_column_order']}/{summary['total']}"),
        "",
        "per database:",
    ]
    for db_id, row in summary["by_db"].items():
        lines.append(f"  {db_id:<30} {row['passed']:>3}/{row['total']}")
    if summary["failures"]:
        lines += ["", "why answers failed:"]
        for status, n in summary["failures"].items():
            lines.append(f"  {status:<12} {n}")
    return "\n".join(lines)


def load_run(path: Path) -> tuple[str, list[QuestionResult]]:
    """Read a saved results.json: (split, results)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["split"], [QuestionResult(**r) for r in data["results"]]


def latest_run(runs_dir: Path, split: str) -> Path | None:
    """The newest results.json for a split, or None if there is none yet."""
    runs = sorted(Path(runs_dir).glob(f"*_{split}*/results.json"))
    return runs[-1] if runs else None
