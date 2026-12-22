"""Lesson retrieval: pick the few lessons that fit a new question.

Uses BM25, the classic search-engine ranking: a lesson scores higher when the words
of its WHEN part also appear in the question, and rare words (like "distinct" or
"youngest") count more than common ones (like "question"). It needs no download
and no model call, so it is fast and gives the same answer every time.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from agentzero.lessons import Lesson

_STOP_TEXT = """a all an and any are as asks ask asked at be by do does each find for from get give had has have
    how i if in list return
    into is it its me need of on or query question questions record records show that the
    their them there these this those to used using value values was what when where which
    who whose with you your"""
STOPWORDS = frozenset(_STOP_TEXT.split())

# Different words for the same SQL idea, so "unique" finds a lesson about "distinct".
SYNONYMS = {
    "unique": "distinct",
    "different": "distinct",
    "number": "count",
    "many": "count",
    "total": "sum",
    "mean": "average",
    "avg": "average",
    "largest": "max",
    "biggest": "max",
    "highest": "max",
    "maximum": "max",
    "most": "max",
    "oldest": "max",
    "smallest": "min",
    "lowest": "min",
    "minimum": "min",
    "least": "min",
    "fewest": "min",
    "youngest": "min",
    "sorted": "order",
    "sort": "order",
    "descending": "order",
    "ascending": "order",
    "common": "frequency",
    "popular": "frequency",
    "frequent": "frequency",
    "often": "frequency",
    "without": "not",
    "no": "not",
    "exclude": "not",
    "absence": "not",
    "absent": "not",
    "never": "not",
    "except": "not",
    "excluding": "not",
}

_WORD = re.compile(r"[a-z]+")


def _stem(word: str) -> str:
    """Very small stemmer: 'countries' -> 'country', 'names' -> 'name', 'grouped' -> 'group'."""
    for suffix, repl, keep in (("ies", "y", 3), ("ing", "", 4), ("ed", "", 4), ("s", "", 3)):
        if word.endswith(suffix) and not word.endswith("ss") and len(word) - len(suffix) >= keep:
            return word[: -len(suffix)] + repl
    return word


def tokenize(text: str) -> list[str]:
    words = []
    for w in _WORD.findall(text.lower()):
        if w in STOPWORDS:
            continue
        w = SYNONYMS.get(w, w)
        words.append(SYNONYMS.get(_stem(w), _stem(w)))
    return words


class BM25:
    """BM25 ranking over a fixed list of short texts."""

    K1 = 1.5
    B = 0.75

    def __init__(self, texts: list[str]):
        self.docs = [Counter(tokenize(t)) for t in texts]
        n = len(self.docs)
        self.avg_len = sum(sum(d.values()) for d in self.docs) / n if n else 0.0
        df = Counter(term for d in self.docs for term in d)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def score(self, question: str, i: int) -> float:
        doc = self.docs[i]
        length = sum(doc.values()) or 1
        total = 0.0
        for term in set(tokenize(question)):
            tf = doc.get(term, 0)
            if not tf:
                continue
            norm = tf + self.K1 * (1 - self.B + self.B * length / (self.avg_len or 1))
            total += self.idf[term] * tf * (self.K1 + 1) / norm
        return total


class LessonRetriever(BM25):
    """Ranks lessons for a question. Build once per run, then call `top` per question."""

    def __init__(self, lessons: list[Lesson]):
        self.lessons = list(lessons)
        super().__init__([les.when for les in self.lessons])

    def top(self, question: str, k: int = 3, min_score: float = 0.5) -> list[Lesson]:
        """The k best lessons for the question; fewer (or none) if nothing fits well."""
        scored = [(self.score(question, i), i) for i in range(len(self.lessons))]
        scored = [(s, i) for s, i in scored if s >= min_score]
        scored.sort(key=lambda si: (-si[0], si[1]))
        return [self.lessons[i] for _, i in scored[:k]]
