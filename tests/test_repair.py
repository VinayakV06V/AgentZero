"""Self-repair: the agent reads the error of a failed query and fixes its own SQL."""

import json

import pytest

from agentzero.agent import SQLAgent
from agentzero.cli import main
from agentzero.data import download_spider, load_examples
from agentzero.evaluate import format_repairs, run_eval
from agentzero.grader import run_query
from agentzero.llm import LLM, Completion

GOOD = "SELECT count(*) FROM product"
BAD = "SELECT count(*) FROM products"  # no such table
BAD_2 = "SELECT count(idd) FROM product"  # no such column


class ScriptedProvider:
    """Gives the replies in order and keeps every prompt it was sent."""

    name = "scripted"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def complete(self, model, system, prompt, max_tokens):
        self.prompts.append(prompt)
        return Completion(self.replies.pop(0))


@pytest.fixture
def examples(fake_spider, tmp_path):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return load_examples(data_dir, ("shop", "zoo"))


def ask(examples, *replies, repairs=2):
    provider = ScriptedProvider(*replies)
    agent = SQLAgent(LLM(provider, "m"), repairs=repairs)
    return agent.answer(examples[0].question, examples[0].db_path), provider.prompts


def test_off_by_default_keeps_the_failed_query(examples):
    provider = ScriptedProvider(BAD)
    answer = SQLAgent(LLM(provider, "m")).answer("Q", examples[0].db_path)
    assert (answer.sql, answer.repairs, len(provider.prompts)) == (BAD, 0, 1)


def test_a_query_that_runs_is_left_alone_even_if_the_rows_are_wrong(examples):
    answer, prompts = ask(examples, "SELECT 99")
    assert (answer.sql, answer.repairs, answer.first_sql) == ("SELECT 99", 0, "")
    assert len(prompts) == 1


def test_the_model_sees_its_query_and_the_error_but_not_the_answer(examples):
    answer, prompts = ask(examples, BAD, GOOD)
    assert (answer.sql, answer.first_sql, answer.repairs) == (GOOD, BAD, 1)
    assert BAD in prompts[1] and "no such table: products" in prompts[1]
    assert "CREATE TABLE product" in prompts[1] and examples[0].question in prompts[1]
    assert prompts[1].count("### SQL") == 1 and prompts[1].endswith("### SQL")
    assert GOOD not in prompts[1].replace(BAD, "")


def test_second_fix_shows_only_the_newest_query(examples):
    answer, prompts = ask(examples, BAD, BAD_2, GOOD)
    assert (answer.sql, answer.first_sql, answer.repairs) == (GOOD, BAD, 2)
    assert "no such column: idd" in prompts[2] and BAD not in prompts[2]


def test_gives_up_after_the_limit(examples):
    answer, prompts = ask(examples, BAD, BAD_2, "SELECT nope", GOOD)
    assert (answer.sql, answer.repairs, len(prompts)) == ("SELECT nope", 2, 3)


def test_stops_early_when_the_model_repeats_itself(examples):
    answer, prompts = ask(examples, BAD, BAD, GOOD)
    assert (answer.sql, answer.repairs, len(prompts)) == (BAD, 1, 2)


def test_an_empty_reply_is_repaired(examples):
    answer, prompts = ask(examples, "", GOOD)
    assert (answer.sql, answer.repairs) == (GOOD, 1)
    assert "no SQL" in prompts[1]


def test_a_query_that_would_change_the_database_is_refused(examples):
    answer, _ = ask(examples, "WITH x AS (SELECT 1) DELETE FROM product", GOOD)
    assert (answer.sql, answer.repairs) == (GOOD, 1)
    assert run_query(examples[0].db_path, GOOD) == [(2,)]  # both products are still there


def test_eval_reports_score_with_and_without_repair(examples):
    # 1: failed, repaired to the right answer; 2: failed, repaired to wrong rows; 3: right
    provider = ScriptedProvider(BAD, GOOD, "SELECT nam FROM product", "SELECT id FROM product",
                                "SELECT max(price) FROM product")
    results = run_eval(SQLAgent(LLM(provider, "m"), repairs=2), examples[:3])
    assert [r.status for r in results] == ["pass", "wrong_rows", "pass"]
    assert [r.repairs for r in results] == [1, 1, 0]
    assert results[0].first_sql == BAD
    text = format_repairs(results)
    assert "2 failed queries, 2 run now, 1 of those right" in text
    assert "without repair: 1/3   with repair: 2/3" in text


@pytest.fixture
def cli_env(fake_spider, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    return tmp_path


def test_eval_and_ask_commands_accept_repair(cli_env, capsys):
    assert main(["eval", "--repair"]) == 0
    out = capsys.readouterr().out
    assert "with self-repair" in out and "score without repair:" in out
    saved = next((cli_env / "runs").glob("*_test_repair/results.json"))
    assert json.loads(saved.read_text(encoding="utf-8"))["max_repairs"] == 2

    assert main(["ask", "How many?", "--db", "shop", "--repair"]) == 0
    assert "first try" not in capsys.readouterr().out  # SELECT 1 runs, nothing to repair
