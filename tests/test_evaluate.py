import json
from dataclasses import replace
from datetime import datetime

import pytest

from agentzero.agent import AgentAnswer
from agentzero.cli import main
from agentzero.data import download_spider, load_examples
from agentzero.evaluate import (
    GOLD_ERROR,
    LLM_ERROR,
    QuestionResult,
    format_summary,
    load_run,
    run_eval,
    save_run,
    summarize,
)
from agentzero.llm import LLMError


class ScriptedAgent:
    """Stands in for SQLAgent: answers each question with a fixed SQL string."""

    def __init__(self, answers: dict[str, str]):
        self.answers = answers
        self.lessons_seen = []

    def answer(self, question, db_path, lessons=None):
        self.lessons_seen.append(lessons)
        sql = self.answers.get(question, "SELECT 1")
        if sql == "RAISE":
            raise LLMError("model is not running")
        return AgentAnswer(sql=sql, prompt="", raw=sql)


@pytest.fixture
def examples(fake_spider, tmp_path):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return load_examples(data_dir, ("shop", "zoo"))


def test_run_eval_grades_every_question(examples):
    agent = ScriptedAgent({
        "How many products are there?": "SELECT COUNT(id) FROM product",  # same answer
        "List product names.": "SELECT price FROM product",  # wrong rows
        "What is the highest price?": "SELECT max(cost) FROM product",  # no such column
    })
    results = run_eval(agent, examples[:3])
    assert [r.status for r in results] == ["pass", "wrong_rows", "sql_error"]
    assert results[0].agent_sql == "SELECT COUNT(id) FROM product"
    assert results[2].detail.startswith("OperationalError")
    assert all(r.seconds >= 0 for r in results)


def test_run_eval_passes_lessons_and_reports_progress(examples):
    agent = ScriptedAgent({})
    seen = []
    run_eval(agent, examples[:2], lessons=["use COUNT"], on_result=lambda i, r: seen.append(i))
    assert agent.lessons_seen == [["use COUNT"], ["use COUNT"]]
    assert seen == [1, 2]


def test_model_error_is_recorded_not_raised(examples):
    agent = ScriptedAgent({"How many products are there?": "RAISE"})
    results = run_eval(agent, examples[:1])
    assert results[0].status == LLM_ERROR
    assert "not running" in results[0].detail


def _result(db_id, status):
    return QuestionResult(db_id + "-0", db_id, "q", "gold", "sql", status)


def test_summarize_counts_score_per_db_and_failures():
    results = [
        _result("shop", "pass"),
        _result("shop", "wrong_rows"),
        _result("zoo", "pass"),
        _result("zoo", "sql_error"),
        _result("zoo", "wrong_rows"),
    ]
    s = summarize(results)
    assert (s["passed"], s["total"], s["score"]) == (2, 5, 0.4)
    assert s["by_db"] == {"shop": {"passed": 1, "total": 2}, "zoo": {"passed": 1, "total": 3}}
    assert s["failures"] == {"wrong_rows": 2, "sql_error": 1}
    text = format_summary(s)
    assert "score: 2/5 (40%)" in text
    assert "wrong_rows" in text


def test_summarize_empty_run():
    assert summarize([])["score"] == 0.0


def test_save_run_writes_results_json(tmp_path):
    now = datetime(2026, 12, 14, 18, 30, 15)
    run_dir = save_run([_result("shop", "pass")], tmp_path, "test", {"model": "m"}, now=now)
    assert run_dir.name == "2026-12-14_183015_test"
    data = json.loads((run_dir / "results.json").read_text())
    assert data["split"] == "test"
    assert data["model"] == "m"
    assert data["summary"]["passed"] == 1
    assert data["results"][0]["status"] == "pass"
    # a second run in the same second gets its own folder
    again = save_run([], tmp_path, "test", now=now)
    assert again != run_dir and again.exists()


def test_load_run_skips_fields_it_does_not_know(tmp_path):
    path = save_run([_result("shop", "pass")], tmp_path, "train") / "results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["results"][0]["repairs"] = 1  # saved by a version that had self-repair
    path.write_text(json.dumps(data), encoding="utf-8")
    split, results = load_run(path)
    assert split == "train" and results[0].passed


# ---------------------------------------------------------------- CLI


@pytest.fixture
def cli_env(fake_spider, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    return tmp_path / "runs"


def test_eval_command_prints_score_and_saves_run(cli_env, capsys):
    assert main(["eval"]) == 0
    out = capsys.readouterr().out
    assert "test question(s)" in out
    assert "score: " in out
    assert "saved: " in out
    files = list(cli_env.glob("*_test/results.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text())
    assert data["provider"] == "fake"
    assert data["summary"]["total"] == len(data["results"]) > 0


def test_eval_command_train_split_and_limit(cli_env, capsys):
    assert main(["eval", "--split", "train", "--limit", "2"]) == 0
    out = capsys.readouterr().out
    assert "running 2 train question(s)" in out
    assert list(cli_env.glob("*_train/results.json"))


def test_eval_without_data_is_a_clear_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(tmp_path / "empty"))
    assert main(["eval"]) == 1
    assert "agentzero data" in capsys.readouterr().out


def test_a_broken_correct_query_does_not_stop_the_run(examples):
    broken = replace(examples[0], gold_sql="SELECT nope FROM product")
    results = run_eval(ScriptedAgent({}), [broken, examples[1]])
    assert [r.status for r in results] == [GOLD_ERROR, "wrong_rows"]
    assert "no such column" in results[0].detail
