"""The answer rules, and the second score that ignores column order."""

import json

import pytest

from agentzero.agent import ANSWER_RULES, SYSTEM_PROMPT, SQLAgent
from agentzero.cli import main
from agentzero.data import download_spider, load_examples
from agentzero.evaluate import format_summary, run_eval, summarize
from agentzero.grader import grade, same_but_column_order
from agentzero.llm import LLM, Completion


@pytest.mark.parametrize(
    "expected, got, ordered, same",
    [
        ([("a", 1), ("b", 2)], [(1, "a"), (2, "b")], False, True),
        ([("a", 1), ("b", 2)], [(2, "b"), (1, "a")], False, True),  # rows moved too
        ([("a", 1), ("b", 2)], [(2, "b"), (1, "a")], True, False),  # but row order matters here
        ([("a", 1), ("b", 2)], [(2, "a"), (1, "b")], False, False),  # columns match, rows do not
        ([("a",)], [("a", 1)], False, False),  # an extra column is still wrong
        ([(1, 1, 2)], [(2, 1, 1)], False, True),
        ([(1, 2, 2)], [(2, 1, 1)], False, False),
        ([], [], False, False),
    ],
)
def test_same_but_column_order(expected, got, ordered, same):
    assert same_but_column_order(expected, got, ordered) is same


@pytest.fixture
def examples(fake_spider, tmp_path):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return load_examples(data_dir, ("shop", "zoo"))


def test_other_column_order_still_fails_but_is_marked(examples):
    db = examples[0].db_path
    g = grade("SELECT price, name FROM product", "SELECT name, price FROM product", db)
    assert not g.passed and g.status == "wrong_rows" and g.column_order_only
    assert "columns in a different order" in g.detail


class Recorder:
    name = "recorder"

    def __init__(self):
        self.systems = []

    def complete(self, model, system, prompt, max_tokens):
        self.systems.append(system)
        return Completion("SELECT 1")


def test_rules_are_only_sent_when_asked_for(examples):
    provider = Recorder()
    for rules in (False, True):
        SQLAgent(LLM(provider, "m"), rules=rules).answer("Q", examples[0].db_path)
    assert provider.systems == [SYSTEM_PROMPT, SYSTEM_PROMPT + ANSWER_RULES]


def test_summary_keeps_the_strict_score_and_adds_the_second_one(examples):
    results = run_eval(SQLAgent(LLM(Recorder(), "m")), examples[:3])
    results[0].status, results[1].column_order_only = "pass", True
    s = summarize(results)
    assert (s["passed"], s["passed_any_column_order"]) == (1, 2)
    text = format_summary(s)
    assert "score: 1/3" in text and "column order is ignored, as Spider does: 2/3" in text


def test_eval_command_accepts_rules(fake_spider, tmp_path, monkeypatch, capsys):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    assert main(["eval", "--split", "train", "--rules"]) == 0
    assert "with the answer rules" in capsys.readouterr().out
    saved = next((tmp_path / "runs").glob("*_train_rules/results.json"))
    assert json.loads(saved.read_text(encoding="utf-8"))["rules"] is True
