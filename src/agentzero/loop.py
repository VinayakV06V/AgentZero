"""The learning loop: practise in rounds, remember, and measure the test score each time.

    round 0: test with an empty memory                        -> score
    round 1: practise the first chunk of training questions,
             remember them, test again                        -> score
    ...
    round N: all training questions practised                 -> score

Memory size against test score is the learning curve. The test questions are only
ever answered, never practised or remembered.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import asdict, dataclass

from agentzero.data import Example
from agentzero.evaluate import QuestionResult, run_eval, summarize
from agentzero.memory import ExampleRetriever, ExperienceStore


@dataclass
class Round:
    round: int
    memory: int  # remembered training questions when the test was taken
    practised: int  # training questions practised in this round
    practice_passed: int  # of those, how many the agent got right while practising
    passed: int  # test questions right
    total: int  # test questions

    @property
    def score(self) -> float:
        return self.passed / self.total if self.total else 0.0

    def as_dict(self) -> dict:
        return {**asdict(self), "score": round(self.score, 4)}


def chunks(train: list[Example], rounds: int, seed: int = 42) -> list[list[Example]]:
    """Split the training questions into `rounds` nearly equal, shuffled chunks."""
    order = sorted(train, key=lambda e: e.id)
    random.Random(seed).shuffle(order)
    size, extra = divmod(len(order), rounds)
    out, start = [], 0
    for r in range(rounds):
        end = start + size + (1 if r < extra else 0)
        out.append(order[start:end])
        start = end
    return out


def learn(
    agent,
    train: list[Example],
    test: list[Example],
    store: ExperienceStore,
    rounds: int = 4,
    top_k: int = 3,
    seed: int = 42,
    on_round: Callable[[Round, list[QuestionResult]], None] | None = None,
    on_step: Callable[[str, int, int, QuestionResult], None] | None = None,
) -> list[Round]:
    """Run round 0 plus `rounds` practice rounds. `store` should start empty for a clean curve."""

    def picker():
        experiences = store.all()
        if not experiences:
            return None
        retriever = ExampleRetriever(experiences)
        return lambda ex: retriever.top(ex.question, ex.db_id, k=top_k, exclude=ex.id)

    def step(phase, n):
        if on_step is None:
            return None
        return lambda i, r: on_step(phase, i, n, r)

    curve = []
    plan = [[]] + chunks(train, rounds, seed)
    for r, chunk in enumerate(plan):
        practice = []
        if chunk:
            practice = run_eval(agent, chunk, pick_examples=picker(),
                                on_result=step("practise", len(chunk)))
            for res in practice:
                store.remember(res)
        results = run_eval(agent, test, pick_examples=picker(),
                           on_result=step("test", len(test)))
        s = summarize(results)
        rnd = Round(
            round=r,
            memory=len(store),
            practised=len(practice),
            practice_passed=sum(p.passed for p in practice),
            passed=s["passed"],
            total=s["total"],
        )
        curve.append(rnd)
        if on_round:
            on_round(rnd, results)
    return curve


def chart(curve: list[Round], width: int = 40) -> str:
    """A text bar chart of the learning curve."""
    lines = ["round  memory  test score"]
    for rnd in curve:
        bar = "#" * round(rnd.score * width)
        lines.append(
            f"{rnd.round:>5}  {rnd.memory:>6}  {bar:<{width}} {rnd.passed}/{rnd.total} "
            f"({rnd.score:.0%})"
        )
    return "\n".join(lines)
