import json
from datetime import datetime

import pytest

from agentzero.cli import main
from agentzero.data import db_file, download_spider
from agentzero.evaluate import LLM_ERROR, QuestionResult, latest_run, load_run, save_run
from agentzero.lessons import Lesson, LessonStore
from agentzero.llm import LLM, FakeProvider
from agentzero.reflect import build_reflect_prompt, parse_lesson, reflect_on

GOOD_REPLY = "WHEN: the question asks how many different things\nDO: use COUNT(DISTINCT column)"


# ---------------------------------------------------------------- lessons table


def _lesson(when="the question says 'different'", do="use DISTINCT", source="shop-0001"):
    return Lesson(when=when, do=do, source_id=source, db_id="shop", failure="wrong_rows")


def test_store_saves_and_lists_lessons(tmp_path):
    store = LessonStore(tmp_path / "lessons.db")
    assert store.add(_lesson())
    assert len(store) == 1
    (saved,) = store.all()
    assert saved.id == 1
    assert saved.as_text() == "WHEN the question says 'different' DO use DISTINCT"
    assert saved.source_id == "shop-0001"
    assert saved.created


def test_store_skips_duplicates_ignoring_case_and_spacing(tmp_path):
    store = LessonStore(tmp_path / "lessons.db")
    assert store.add(_lesson())
    assert not store.add(_lesson(when="The question  says 'different'.", do="Use DISTINCT."))
    assert len(store) == 1


def test_store_survives_reopening_and_can_be_cleared(tmp_path):
    LessonStore(tmp_path / "lessons.db").add(_lesson())
    store = LessonStore(tmp_path / "lessons.db")
    assert store.sources() == {"shop-0001"}
    assert store.clear() == 1
    assert len(store) == 0


def test_store_rejects_empty_lessons(tmp_path):
    assert not LessonStore(tmp_path / "lessons.db").add(_lesson(when="  "))


# ---------------------------------------------------------------- parsing


@pytest.mark.parametrize(
    "reply",
    [
        GOOD_REPLY,
        "**WHEN:** the question asks how many different things\n**DO:** use COUNT(DISTINCT column).",
        (
            "Sure! Here is the lesson.\n\nWHEN: the question asks how many different things\n"
            "DO: use COUNT(DISTINCT column)"
        ),
        "WHEN the question asks how many different things DO use COUNT(DISTINCT column)",
    ],
)
def test_parse_lesson_accepts_common_formats(reply):
    assert parse_lesson(reply) == (
        "the question asks how many different things",
        "use COUNT(DISTINCT column)",
    )


@pytest.mark.parametrize(
    "reply",
    ["", "I am not sure.", "WHEN: something", "WHEN: \nDO: ", "WHEN: a\nDO: " + "word " * 60],
)
def test_parse_lesson_rejects_unusable_replies(reply):
    assert parse_lesson(reply) is None


def test_parse_drops_repeated_labels_and_keeps_sql_case():
    when, do = parse_lesson("WHEN: When a query groups rows\nDO: Use HAVING for COUNT(*) filters")
    assert (when, do) == ("a query groups rows", "use HAVING for COUNT(*) filters")


def test_parse_does_not_mistake_dont_for_do():
    assert parse_lesson("WHEN: x happens\nDon't do anything") is None


# ---------------------------------------------------------------- reflecting


@pytest.fixture
def data_dir(fake_spider, tmp_path):
    d = tmp_path / "data"
    download_spider(d, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return d


def _failed(status="wrong_rows", agent_sql="SELECT count(name) FROM product"):
    return QuestionResult(
        id="shop-0001",
        db_id="shop",
        question="How many different product names?",
        gold_sql="SELECT count(DISTINCT name) FROM product",
        agent_sql=agent_sql,
        status=status,
        detail="expected 1 row(s), got 1",
    )


def test_reflect_prompt_has_everything_the_model_needs(data_dir):
    prompt = build_reflect_prompt(_failed(), "CREATE TABLE product (...)")
    for part in ("CREATE TABLE product", "How many different", "count(name)",
                 "count(DISTINCT name)", "wrong_rows", "WHEN:", "DO:"):
        assert part in prompt


def test_reflect_on_failure_makes_a_lesson(data_dir):
    llm = LLM(FakeProvider(default=GOOD_REPLY), "m")
    ref = reflect_on(llm, _failed(), db_file(data_dir, "shop"))
    assert ref.lesson is not None
    assert ref.lesson.do == "use COUNT(DISTINCT column)"
    assert (ref.lesson.source_id, ref.lesson.failure) == ("shop-0001", "wrong_rows")


def test_reflect_skips_passes_model_errors_and_bad_replies(data_dir):
    db = db_file(data_dir, "shop")
    llm = LLM(FakeProvider(default="no idea"), "m")
    assert reflect_on(llm, _failed(status="pass"), db).lesson is None
    assert "model call failed" in reflect_on(llm, _failed(status=LLM_ERROR), db).reason
    assert "WHEN/DO" in reflect_on(llm, _failed(), db).reason


# ---------------------------------------------------------------- saved runs


def test_load_run_and_latest_run(tmp_path):
    save_run([_failed()], tmp_path, "train", now=datetime(2026, 12, 16, 9, 0, 0))
    newer = save_run([_failed()], tmp_path, "train", now=datetime(2026, 12, 16, 10, 0, 0))
    save_run([_failed()], tmp_path, "test", now=datetime(2026, 12, 16, 11, 0, 0))
    path = latest_run(tmp_path, "train")
    assert path == newer / "results.json"
    split, results = load_run(path)
    assert split == "train"
    assert results[0] == _failed()
    assert latest_run(tmp_path / "none", "train") is None


# ---------------------------------------------------------------- CLI


@pytest.fixture
def cli_env(data_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    return tmp_path / "runs"


def test_reflect_needs_a_training_run_first(cli_env, capsys):
    assert main(["reflect"]) == 1
    assert "eval --split train" in capsys.readouterr().out


def test_reflect_refuses_test_runs(cli_env, capsys):
    run = save_run([_failed()], cli_env, "test")
    assert main(["reflect", "--run", str(run / "results.json")]) == 1
    assert "only come from training" in capsys.readouterr().out


def test_reflect_then_lessons_end_to_end(cli_env, capsys, monkeypatch, tmp_path):
    # the fake model answers "SELECT 1" to every question, so every train question fails;
    # reflection replies are not in WHEN/DO format, so first check that is handled
    assert main(["eval", "--split", "train"]) == 0
    assert main(["reflect"]) == 0
    out = capsys.readouterr().out
    assert "no lesson (reply was not in WHEN/DO format)" in out
    assert "new lessons: 0" in out

    # now a model that writes proper lessons
    monkeypatch.setattr(
        "agentzero.llm.make_provider", lambda *a, **k: FakeProvider(default=GOOD_REPLY)
    )
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache2"))  # skip cached replies
    assert main(["reflect"]) == 0
    out = capsys.readouterr().out
    assert "new lessons: 1" in out  # every failure gave the same lesson: one saved
    assert "same lesson as one we already have" in out

    assert main(["lessons"]) == 0
    out = capsys.readouterr().out
    assert "WHEN the question asks how many different things" in out
    assert "1 lesson(s)" in out

    assert main(["lessons", "--clear"]) == 0
    assert "deleted 1" in capsys.readouterr().out


def test_lessons_when_empty(cli_env, capsys):
    assert main(["lessons"]) == 0
    assert "no lessons yet" in capsys.readouterr().out


def test_results_json_round_trips(tmp_path):
    run = save_run([_failed()], tmp_path, "train")
    data = json.loads((run / "results.json").read_text())
    assert data["results"][0]["agent_sql"] == "SELECT count(name) FROM product"
