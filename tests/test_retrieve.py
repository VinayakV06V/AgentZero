import json

import pytest

from agentzero.agent import AgentAnswer, build_prompt
from agentzero.cli import main
from agentzero.data import download_spider, load_examples
from agentzero.evaluate import run_eval
from agentzero.lessons import Lesson, LessonStore
from agentzero.retrieve import LessonRetriever, tokenize

WHENS = [
    "the question asks for distinct values",
    "the question asks for the most extreme value (youngest or oldest)",
    "names should exclude names found in another table",
    "you need to filter groups based on a count",
    "calculating an average based on a join condition",
]


def _lessons(whens=WHENS):
    return [Lesson(when=w, do=f"fix {i}", source_id=f"t-{i}", db_id="t", failure="wrong_rows")
            for i, w in enumerate(whens)]


def test_tokenize_drops_filler_stems_and_maps_synonyms():
    assert tokenize("How many different countries are there?") == ["count", "distinct", "country"]
    assert tokenize("Who is the youngest singer?") == ["min", "singer"]
    assert "not" in tokenize("dogs that never had treatment")
    assert tokenize("grouped names") == ["group", "name"]
    assert tokenize("class") == ["class"]  # "ss" words keep their ending


@pytest.mark.parametrize(
    ("question", "best"),
    [
        ("How many different countries are there?", 0),
        ("Who is the oldest student?", 1),
        ("List the names of owners without any dogs.", 2),
        ("What is the average age of the dogs?", 4),
    ],
)
def test_the_right_lesson_comes_first(question, best):
    r = LessonRetriever(_lessons())
    assert r.top(question)[0].when == WHENS[best]


def test_top_returns_at_most_k_and_nothing_when_unrelated():
    r = LessonRetriever(_lessons())
    assert len(r.top("names distinct oldest average count", k=2)) == 2
    assert r.top("Hello there") == []


def test_retriever_with_no_lessons():
    assert LessonRetriever([]).top("anything") == []


def test_prompt_marks_lessons_as_optional():
    prompt = build_prompt("Q?", "CREATE TABLE t (a)", ["WHEN x DO y"])
    assert "only if it fits" in prompt
    assert "- WHEN x DO y" in prompt


# ---------------------------------------------------------------- eval with lessons


class EchoAgent:
    def __init__(self):
        self.seen = []

    def answer(self, question, db_path, lessons=None):
        self.seen.append(lessons)
        return AgentAnswer(sql="SELECT 1", prompt="", raw="")


@pytest.fixture
def examples(fake_spider, tmp_path):
    d = tmp_path / "data"
    download_spider(d, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return load_examples(d, ("shop", "zoo"))


def test_run_eval_picks_lessons_per_question_and_records_them(examples):
    agent = EchoAgent()
    results = run_eval(agent, examples[:2], pick_lessons=lambda ex: [f"lesson for {ex.id}"])
    assert agent.seen == [["lesson for shop-0000"], ["lesson for shop-0001"]]
    assert results[1].lessons_used == ["lesson for shop-0001"]


def test_results_without_lessons_record_an_empty_list(examples):
    assert run_eval(EchoAgent(), examples[:1])[0].lessons_used == []


@pytest.fixture
def cli_env(examples, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    return data_dir


def test_eval_with_lessons_needs_lessons(cli_env, capsys):
    assert main(["eval", "--lessons"]) == 1
    assert "no lessons yet" in capsys.readouterr().out


def test_eval_with_lessons_uses_only_verified_ones(cli_env, capsys):
    LessonStore(cli_env / "lessons.db").add(_lessons()[0])  # status: new
    assert main(["eval", "--lessons"]) == 1
    assert "Run `python -m agentzero verify` first" in capsys.readouterr().out


def test_eval_and_ask_with_lessons(cli_env, tmp_path, capsys):
    store = LessonStore(cli_env / "lessons.db")
    for les in _lessons(["the question asks how many things", "the question asks for names"]):
        store.add(les)
    for les in store.all():
        store.set_status(les.id, "verified")

    assert main(["eval", "--lessons", "--top-k", "1"]) == 0
    out = capsys.readouterr().out
    assert "with up to 1 of 2 lesson(s) per question" in out
    (path,) = (tmp_path / "runs").glob("*_test_lessons/results.json")
    data = json.loads(path.read_text())
    assert (data["lessons"], data["top_k"]) == (2, 1)
    assert all(len(r["lessons_used"]) <= 1 for r in data["results"])

    assert main(["ask", "How many products are there?", "--db", "shop", "--lessons"]) == 0
    out = capsys.readouterr().out
    assert "lessons:     1 picked" in out
    assert "WHEN the question asks how many things" in out
