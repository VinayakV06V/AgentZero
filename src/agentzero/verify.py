"""Lesson quality control: keep a lesson only if it fixes the question it came from.

Each new lesson is tried on its own training question, with that lesson alone in the
prompt. If the agent now gets the question right, the lesson is "verified" and will be
used on new questions. If not, it is "rejected": it stays in the table, so you can see
it, but the agent never reads it. Only training questions are involved.
"""

from __future__ import annotations

from dataclasses import dataclass

from agentzero.data import Example
from agentzero.grader import grade
from agentzero.lessons import REJECTED, VERIFIED, Lesson
from agentzero.llm import LLMError


@dataclass
class Check:
    lesson: Lesson
    status: str  # verified or rejected
    detail: str = ""  # why it was rejected


def check_lesson(agent, lesson: Lesson, example: Example) -> Check:
    """Re-ask the lesson's own question with only this lesson in the prompt."""
    try:
        answer = agent.answer(example.question, example.db_path, [lesson.as_text()])
    except LLMError as err:
        return Check(lesson, REJECTED, f"model error: {err}")
    g = grade(answer.sql, example.gold_sql, example.db_path)
    if g.passed:
        return Check(lesson, VERIFIED)
    return Check(lesson, REJECTED, f"still {g.status}" + (f": {g.detail}" if g.detail else ""))
