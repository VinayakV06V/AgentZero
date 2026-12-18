import sqlite3

import pytest

from agentzero.agent import AgentAnswer
from agentzero.cli import main
from agentzero.data import download_spider, load_examples
from agentzero.lessons import NEW, REJECTED, VERIFIED, Lesson, LessonStore
from agentzero.llm import LLMError
from agentzero.verify import check_lesson

# shop-0000 is "How many products are there?" -> SELECT count(*) FROM product (2 rows in shop)
GOOD = Lesson(when="the question asks how many", do="use COUNT(*)", source_id="shop-0000",
              db_id="shop", failure="wrong_rows", id=1)
BAD = Lesson(when="always", do="use != instead of <>", source_id="shop-0000",
             db_id="shop", failure="wrong_rows", id=2)


class LessonAwareAgent:
    """Answers correctly only when the prompt contains the COUNT lesson."""

    def __init__(self, fail=False):
        self.fail = fail
        self.seen = []

    def answer(self, question, db_path, lessons=None):
        if self.fail:
            raise LLMError("model is not running")
        self.seen.append(lessons)
        ok = any("COUNT(*)" in text for text in lessons or [])
        sql = "SELECT count(*) FROM product" if ok else "SELECT 1"
        return AgentAnswer(sql=sql, prompt="", raw=sql)


@pytest.fixture
def data_dir(fake_spider, tmp_path):
    d = tmp_path / "data"
    download_spider(d, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return d


@pytest.fixture
def example(data_dir):
    return {e.id: e for e in load_examples(data_dir, ("shop", "zoo"))}["shop-0000"]


def test_lesson_that_fixes_its_question_is_verified(example):
    agent = LessonAwareAgent()
    check = check_lesson(agent, GOOD, example)
    assert check.status == VERIFIED
    assert agent.seen == [["WHEN the question asks how many DO use COUNT(*)"]]  # only this lesson


def test_lesson_that_does_not_help_is_rejected(example):
    check = check_lesson(LessonAwareAgent(), BAD, example)
    assert check.status == REJECTED
    assert check.detail.startswith("still wrong_rows")


def test_model_error_rejects_with_reason(example):
    check = check_lesson(LessonAwareAgent(fail=True), GOOD, example)
    assert (check.status, check.detail) == (REJECTED, "model error: model is not running")


# ---------------------------------------------------------------- lessons table status


def test_status_is_saved_counted_and_filtered(tmp_path):
    store = LessonStore(tmp_path / "lessons.db")
    store.add(GOOD)
    store.add(BAD)
    assert store.counts() == {NEW: 2, VERIFIED: 0, REJECTED: 0}
    first, second = store.all()
    store.set_status(first.id, VERIFIED)
    store.set_status(second.id, REJECTED)
    assert [les.do for les in store.all(VERIFIED)] == ["use COUNT(*)"]
    assert store.counts() == {NEW: 0, VERIFIED: 1, REJECTED: 1}
    with pytest.raises(ValueError):
        store.set_status(first.id, "maybe")


def test_old_lessons_db_gets_a_status_column(tmp_path):
    path = tmp_path / "lessons.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE lessons (id INTEGER PRIMARY KEY AUTOINCREMENT, when_text TEXT NOT NULL, "
        "do_text TEXT NOT NULL, source_id TEXT NOT NULL, db_id TEXT NOT NULL, "
        "failure TEXT NOT NULL, created TEXT NOT NULL, UNIQUE (when_text, do_text))"
    )
    con.execute("INSERT INTO lessons VALUES (1, 'w', 'd', 's', 'db', 'f', 'now')")
    con.commit()
    con.close()
    (old,) = LessonStore(path).all()
    assert old.status == NEW


# ---------------------------------------------------------------- CLI


@pytest.fixture
def cli_env(data_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    monkeypatch.setattr("agentzero.agent.SQLAgent", lambda llm: LessonAwareAgent())
    return data_dir


def test_verify_command_keeps_and_drops(cli_env, capsys):
    store = LessonStore(cli_env / "lessons.db")
    store.add(GOOD)
    store.add(BAD)
    assert main(["verify"]) == 0
    out = capsys.readouterr().out
    assert "KEEP  #1 WHEN the question asks how many DO use COUNT(*)" in out
    assert "DROP  #2" in out
    assert "verified: 1   rejected: 1   not checked: 0" in out

    assert main(["verify"]) == 0  # nothing new left
    assert "nothing to check" in capsys.readouterr().out

    assert main(["lessons"]) == 0
    out = capsys.readouterr().out
    assert "status: verified" in out and "status: rejected" in out
    assert "2 lesson(s): 1 verified, 1 rejected, 0 not checked yet" in out


def test_verify_again_rechecks_everything(cli_env, capsys):
    store = LessonStore(cli_env / "lessons.db")
    store.add(GOOD)
    store.set_status(store.all()[0].id, REJECTED)
    assert main(["verify", "--again"]) == 0
    assert store.all()[0].status == VERIFIED
