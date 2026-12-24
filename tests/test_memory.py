import json
from dataclasses import replace

import pytest

from agentzero.agent import AgentAnswer, build_prompt
from agentzero.cli import main
from agentzero.data import download_spider, load_examples, split_examples, without_repeats
from agentzero.evaluate import QuestionResult, run_eval, save_run
from agentzero.memory import ExampleRetriever, Experience, ExperienceStore


def _result(id_, question, passed=False, db="shop"):
    return QuestionResult(
        id=id_, db_id=db, question=question, gold_sql=f"SELECT '{id_}'",
        agent_sql="SELECT 1", status="pass" if passed else "wrong_rows",
    )


# ---------------------------------------------------------------- store


def test_remember_adds_then_updates(tmp_path):
    store = ExperienceStore(tmp_path / "memory.db")
    assert store.remember(_result("shop-0001", "How many products?"))
    assert not store.remember(_result("shop-0001", "How many products?", passed=True))
    (exp,) = store.all()
    assert (exp.passed, exp.attempts, exp.gold_sql) == (True, 2, "SELECT 'shop-0001'")
    assert len(store) == 1
    assert store.clear() == 1


# ---------------------------------------------------------------- retrieval


def _exp(id_, question, db="shop"):
    return Experience(id_, db, question, f"SQL for {id_}", "", False)


MEMORY = [
    _exp("shop-1", "How many products are there?"),
    _exp("shop-2", "List the names of products under 10 dollars."),
    _exp("zoo-1", "How many animals are there?", db="zoo"),
    _exp("zoo-2", "What is the name of the oldest animal?", db="zoo"),
]


def test_most_similar_same_database_first():
    r = ExampleRetriever(MEMORY)
    top = r.top("How many animals live in the zoo?", "zoo")
    assert top[0].id == "zoo-1"
    # same words, other database: the same-database bonus wins
    assert r.top("How many are there?", "zoo")[0].db_id == "zoo"


def test_exclude_and_k_and_no_match():
    r = ExampleRetriever(MEMORY)
    assert "shop-1" not in [e.id for e in r.top("How many products are there?", "shop",
                                                exclude="shop-1")]
    assert len(r.top("how many products animals names oldest", "shop", k=2)) == 2
    assert r.top("Hello", "shop") == []


def test_prompt_shows_examples_before_the_question():
    prompt = build_prompt("Q now?", "CREATE TABLE t (a)", examples=[("Q before?", "SELECT a FROM t")])
    assert "Similar questions solved before" in prompt
    assert "Question: Q before?\nSQL: SELECT a FROM t" in prompt
    assert prompt.index("Q before?") < prompt.index("### Question\nQ now?")


# ---------------------------------------------------------------- eval with examples


class RecordingAgent:
    def __init__(self):
        self.calls = []

    def answer(self, question, db_path, lessons=None, examples=None):
        self.calls.append(examples)
        return AgentAnswer(sql="SELECT 1", prompt="", raw="")


@pytest.fixture
def examples(fake_spider, tmp_path):
    d = tmp_path / "data"
    download_spider(d, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return load_examples(d, ("shop", "zoo"))


def test_run_eval_passes_examples_and_records_ids(examples):
    agent = RecordingAgent()
    results = run_eval(agent, examples[:1], pick_examples=lambda ex: [MEMORY[0]])
    assert agent.calls == [[("How many products are there?", "SQL for shop-1")]]
    assert results[0].examples_used == ["shop-1"]


# ---------------------------------------------------------------- CLI


@pytest.fixture
def cli_env(examples, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    return tmp_path / "runs"


def test_remember_refuses_missing_and_test_runs(cli_env, capsys):
    assert main(["remember"]) == 1
    assert "eval --split train" in capsys.readouterr().out
    run = save_run([_result("shop-0001", "q")], cli_env, "test")
    assert main(["remember", "--run", str(run / "results.json")]) == 1
    assert "Only training questions" in capsys.readouterr().out


def test_eval_with_examples_needs_memory(cli_env, capsys):
    assert main(["eval", "--examples"]) == 1
    assert "memory is empty" in capsys.readouterr().out


def test_train_remember_memory_then_eval_and_ask_with_examples(cli_env, tmp_path, capsys):
    assert main(["eval", "--split", "train"]) == 0
    assert main(["remember"]) == 0
    out = capsys.readouterr().out
    assert "new, 0 updated" in out
    assert main(["remember"]) == 0  # same run again: everything is an update
    assert " 0 new" in capsys.readouterr().out

    assert main(["memory"]) == 0
    assert "remembered training question(s)" in capsys.readouterr().out

    assert main(["eval", "--examples", "--top-k", "2"]) == 0
    out = capsys.readouterr().out
    assert "similar solved question(s) from" in out
    (path,) = cli_env.glob("*_test_examples/results.json")
    data = json.loads(path.read_text())
    train_ids = {e.id for e in ExperienceStore(tmp_path / "data" / "memory.db").all()}
    for r in data["results"]:
        assert r["id"] not in train_ids  # test questions are never in memory
        assert set(r["examples_used"]) <= train_ids
        assert len(r["examples_used"]) <= 2

    assert main(["ask", "How many animals are there?", "--db", "zoo", "--examples"]) == 0
    assert "similar solved question(s)" in capsys.readouterr().out

    assert main(["memory", "--clear"]) == 0
    assert "forgot" in capsys.readouterr().out


# ---------------------------------------------------------------- fair test: no repeated questions


def test_repeats_of_test_questions_are_left_out(examples):
    test = [examples[0]]  # SELECT count(*) FROM product
    twin = replace(examples[1], question="Count the products.", gold_sql="select COUNT( * )\nfrom product;")
    other_db = replace(twin, db_id="zoo")
    assert without_repeats([twin, other_db, examples[2]], test) == [other_db, examples[2]]


def test_eval_never_shows_the_sql_of_a_test_question(cli_env, tmp_path, capsys):
    """Memory made with another seed, or a rewording of a test question, must not leak."""
    _, test = split_examples(load_examples(tmp_path / "data", ("shop", "zoo")))
    store = ExperienceStore(tmp_path / "data" / "memory.db")
    for ex in test:
        for id_ in (ex.id, ex.id + "-reworded"):
            store.remember(QuestionResult(id_, ex.db_id, ex.question, ex.gold_sql, "", "pass"))
    assert main(["eval", "--examples"]) == 0
    assert "left out" in capsys.readouterr().out
    (path,) = cli_env.glob("*_test_examples/results.json")
    assert all(r["examples_used"] == [] for r in json.loads(path.read_text())["results"])

    assert main(["ask", "--example", test[0].id, "--examples"]) == 0
    assert test[0].id + "-reworded" not in capsys.readouterr().out
