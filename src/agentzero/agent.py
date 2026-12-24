"""The SQL agent: English question + database in, one SQLite query out.

The prompt can also hold lessons, worked examples, sample rows and answer rules. All are off
unless asked for, so each one can be measured against the plain agent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from agentzero.data import get_sample_rows, get_schema
from agentzero.llm import LLM

SYSTEM_PROMPT = (
    "You are an expert at writing SQLite queries. "
    "Given a database schema and a question, write ONE SQLite query that answers it. "
    "Use only tables and columns that exist in the schema. "
    "Reply with the query inside a ```sql code block and nothing else."
)

# Extra instructions, off by default. They come from the mistakes on practice questions:
# the right data with an extra column, or with the columns in another order.
ANSWER_RULES = (
    "Return only the columns the question asks for, in the order the question mentions them. "
    "Do not add columns that are only needed for joining, counting or sorting."
)


@dataclass
class AgentAnswer:
    sql: str  # the query we will run
    prompt: str  # exactly what was sent, kept for debugging and the dashboard
    raw: str  # the model's full reply


def build_prompt(
    question: str,
    schema: str,
    lessons: list[str] | None = None,
    examples: list[tuple[str, str]] | None = None,
    samples: str = "",
    rules: bool = False,
) -> str:
    """The prompt: schema, then the optional parts, then the question.

    `samples` are a few rows per table, `examples` are solved questions (question, SQL).
    `rules` adds ANSWER_RULES after the question, where a small model follows them best.
    """
    parts = [f"### Database schema\n{schema}"]
    if samples:
        parts.append(f"### First rows of each table\n{samples}")
    if lessons:
        tips = "\n".join(f"- {lesson}" for lesson in lessons)
        parts.append(
            "### Lessons from earlier mistakes (follow one only if it fits this question)\n"
            + tips
        )
    if examples:
        shown = "\n\n".join(f"Question: {q}\nSQL: {sql}" for q, sql in examples)
        parts.append(
            "### Similar questions solved before (their SQL is correct; copy the pattern, "
            "not the exact tables, unless the schema is the same)\n" + shown
        )
    parts.append(f"### Question\n{question}")
    if rules:
        parts.append(f"### Which columns to return\n{ANSWER_RULES}")
    parts.append("### SQL")
    return "\n\n".join(parts)


_FENCED = re.compile(r"```(?:sql|sqlite)?\s*\n?(.*?)```", re.DOTALL | re.IGNORECASE)
# Where the query starts: a line beginning with SELECT/WITH (any case), else an
# upper-case SELECT/WITH anywhere (so "we select the names" in prose is skipped).
_LINE_START = re.compile(r"^\s*(WITH|SELECT)\b", re.IGNORECASE | re.MULTILINE)
_UPPER_START = re.compile(r"\b(WITH|SELECT)\b")
# The pieces of a query: quoted text (kept exactly), comments, the final ;, spaces, the rest.
_PIECES = re.compile(
    r"""(?P<quoted>'(?:[^']|'')*'|"(?:[^"]|"")*"|`[^`]*`|\[[^\]]*\])"""
    r"|(?P<skip>--[^\n]*|/\*.*?\*/|\s+)|(?P<end>;)|(?P<other>.)",
    re.DOTALL,
)


def one_line(sql: str) -> str:
    """The first statement on one line with single spaces, without comments.

    Text in quotes is data, so a `;`, `--` or double space inside it is left alone.
    """
    out = []
    for piece in _PIECES.finditer(sql):
        if piece["end"]:
            break
        if piece["skip"]:
            if out and out[-1] != " ":
                out.append(" ")
        else:
            out.append(piece[0])
    return "".join(out).strip()


def extract_sql(reply: str) -> str:
    """Pull the SQL query out of a model reply.

    Handles ```sql fences, chatty text around the query, and several statements
    (only the first is kept, since the grader runs one query).
    """
    match = _FENCED.search(reply)
    text = match.group(1) if match else reply
    start = _LINE_START.search(text) or _UPPER_START.search(text)
    if start:
        text = text[start.start() :]
    return one_line(text)


class SQLAgent:
    def __init__(self, llm: LLM, rules: bool = False, samples: bool = False):
        self.llm = llm
        self.rules = rules  # add ANSWER_RULES to the prompt
        self.samples = samples  # show the first rows of each table

    def answer(
        self,
        question: str,
        db_path: Path,
        lessons: list[str] | None = None,
        examples: list[tuple[str, str]] | None = None,
    ) -> AgentAnswer:
        samples = get_sample_rows(db_path) if self.samples else ""
        prompt = build_prompt(
            question, get_schema(db_path), lessons, examples, samples, self.rules
        )
        raw = self.llm.ask(prompt, system=SYSTEM_PROMPT)
        return AgentAnswer(sql=extract_sql(raw), prompt=prompt, raw=raw)
