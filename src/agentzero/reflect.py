"""Reflection: turn each failed training question into one reusable lesson.

The model sees the question, the table layout, its own wrong SQL, the correct SQL
and why the grader failed it, and writes one general rule:

    WHEN <situation that will come up again>
    DO <what to do differently>

Only training questions are used. Test questions are never reflected on, so a
better test score later means the agent learned something general, not the answers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agentzero.data import get_schema
from agentzero.evaluate import GOLD_ERROR, LLM_ERROR, QuestionResult
from agentzero.lessons import Lesson
from agentzero.llm import LLM, LLMError

REFLECT_SYSTEM = (
    "You review mistakes made by a text-to-SQL agent on SQLite databases and write short, "
    "general lessons it can reuse on new questions about other databases."
)

REFLECT_TEMPLATE = """The agent answered a question with the wrong SQL.

### Database schema
{schema}

### Question
{question}

### Agent's SQL (wrong)
{agent_sql}

### Correct SQL
{gold_sql}

### What went wrong
{failure}: {detail}

Write ONE lesson that would have prevented this mistake and also helps on other questions.
Rules:
- Describe the situation by the wording or pattern of the question, not by this exact question.
- Do not copy table names, column names or values from this database.
- Keep each part under 25 words.

Reply in exactly this format and nothing else:
WHEN: <the situation>
DO: <what to do>"""

# "WHEN: ..." / "**DO:** ..." on their own lines (markdown decoration allowed) ...
_WHEN = re.compile(r"^[^\w\n]*when[^\w\n]*:(.+)$", re.IGNORECASE | re.MULTILINE)
_DO = re.compile(r"^[^\w\n]*do[^\w\n]*:(.+)$", re.IGNORECASE | re.MULTILINE)
# ... or both on one line: "WHEN the question ... DO use ..."
_ONE_LINE = re.compile(r"\bwhen\b:?(.+?)\bdo\b:?(.+)$", re.IGNORECASE | re.MULTILINE)

MAX_PART_WORDS = 40


def _clean(part: str) -> str:
    text = part.strip().strip("*`\"' ,").rstrip(".").strip()
    # the model sometimes repeats the label: "WHEN: when a query ..." -> "a query ..."
    text = re.sub(r"^(when|do)\b\s*:?\s*", "", text, flags=re.IGNORECASE)
    return text[:1].lower() + text[1:] if text[:2].istitle() else text


def parse_lesson(reply: str) -> tuple[str, str] | None:
    """Pull (when, do) out of the model's reply, or None if it didn't follow the format."""
    when, do = _WHEN.search(reply), _DO.search(reply)
    if when and do:
        raw = (when.group(1), do.group(1))
    else:
        one = _ONE_LINE.search(reply)
        if not one:
            return None
        raw = (one.group(1), one.group(2))
    parts = tuple(_clean(p) for p in raw)
    if not all(parts) or any(len(p.split()) > MAX_PART_WORDS for p in parts):
        return None
    return parts


def build_reflect_prompt(result: QuestionResult, schema: str) -> str:
    return REFLECT_TEMPLATE.format(
        schema=schema,
        question=result.question,
        agent_sql=result.agent_sql or "(empty)",
        gold_sql=result.gold_sql,
        failure=result.status,
        detail=result.detail or "no detail",
    )


@dataclass
class Reflection:
    result: QuestionResult
    lesson: Lesson | None  # None when the model's reply could not be used
    reason: str = ""  # why there is no lesson


def reflect_on(llm: LLM, result: QuestionResult, db_path) -> Reflection:
    """Ask the model for one lesson about one failed question."""
    if result.passed:
        return Reflection(result, None, "question passed, nothing to learn")
    if result.status == LLM_ERROR:
        return Reflection(result, None, "model call failed, no SQL to learn from")
    if result.status == GOLD_ERROR:
        return Reflection(result, None, "the correct SQL did not run, nothing to learn from")
    prompt = build_reflect_prompt(result, get_schema(db_path))
    try:
        reply = llm.ask(prompt, system=REFLECT_SYSTEM)
    except LLMError as err:
        return Reflection(result, None, f"model error: {err}")
    parsed = parse_lesson(reply)
    if parsed is None:
        return Reflection(result, None, "reply was not in WHEN/DO format")
    when, do = parsed
    lesson = Lesson(when=when, do=do, source_id=result.id, db_id=result.db_id, failure=result.status)
    return Reflection(result, lesson)
