import json
from dataclasses import replace

import pytest

from agentzero.agent import AgentAnswer
from agentzero.cli import main
from agentzero.data import download_spider, load_examples, split_examples
from agentzero.loop import Round, chart, chunks, learn
from agentzero.memory import ExperienceStore


class CopyingAgent:
    """Gets a question right only if memory showed it an example with the same first word.

    That is enough to make the score depend on how much has been practised.
    """

    def answer(self, question, db_path, lessons=None, examples=None):
        first = question.split()[0]
        for q, sql in examples or []:
            if q.split()[0] == first and "count" in sql.lower() and "many" in question.lower():
                return AgentAnswer(sql="SELECT count(*) FROM product", prompt="", raw="")
        return AgentAnswer(sql="SELECT 1", prompt="", raw="")


@pytest.fixture
def split(fake_spider, tmp_path):
    d = tmp_path / "data"
    download_spider(d, ("shop", "zoo"), base_url=fake_spider.as_uri())
    return split_examples(load_examples(d, ("shop", "zoo")), test_fraction=0.3)


def test_chunks_cover_training_once_in_nearly_equal_parts(split):
    train, _ = split
    parts = chunks(train, 2)
    assert len(parts) == 2
    assert sorted(e.id for p in parts for e in p) == sorted(e.id for e in train)
    assert abs(len(parts[0]) - len(parts[1])) <= 1
    assert chunks(train, 2) == parts  # same seed, same order


def test_learn_runs_round_zero_then_each_round(split, tmp_path):
    train, test = split
    store = ExperienceStore(tmp_path / "memory.db")
    seen = []
    curve = learn(CopyingAgent(), train, test, store, rounds=2,
                  on_round=lambda rnd, results: seen.append((rnd.round, len(results))))
    assert [r.round for r in curve] == [0, 1, 2]
    assert [r.memory for r in curve] == [0, len(chunks(train, 2)[0]), len(train)]
    assert curve[0].practised == 0
    assert sum(r.practised for r in curve) == len(train)
    assert seen == [(0, len(test)), (1, len(test)), (2, len(test))]
    # test questions are never remembered
    remembered = {e.id for e in store.all()}
    assert remembered == {e.id for e in train}
    assert not remembered & {e.id for e in test}


def test_round_score_and_chart():
    curve = [Round(0, 0, 0, 0, 3, 6), Round(1, 4, 4, 2, 6, 6)]
    assert curve[1].score == 1.0
    assert curve[0].as_dict()["score"] == 0.5
    text = chart(curve, width=10)
    assert "#####      3/6 (50%)" in text
    assert "########## 6/6 (100%)" in text


@pytest.fixture
def cli_env(fake_spider, tmp_path, monkeypatch):
    d = tmp_path / "data"
    download_spider(d, ("shop", "zoo"), base_url=fake_spider.as_uri())
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(d))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    return tmp_path


def test_learn_command_saves_curve_and_rounds(cli_env, capsys):
    assert main(["learn", "--rounds", "2"]) == 0
    out = capsys.readouterr().out
    assert "round 0: memory 0 -> test" in out
    assert "round 2:" in out
    assert "round  memory  test score" in out
    (run_dir,) = (cli_env / "runs").glob("*_learn")
    curve = json.loads((run_dir / "curve.json").read_text())
    assert [r["round"] for r in curve["curve"]] == [0, 1, 2]
    assert (run_dir / "round_2.json").exists()
    assert (run_dir / "memory.db").exists()
    # the main memory is not touched
    assert not (cli_env / "data" / "memory.db").exists()


def test_learn_rejects_zero_rounds(cli_env, capsys):
    assert main(["learn", "--rounds", "0"]) == 2


def test_learn_never_practises_a_rewording_of_a_test_question(cli_env, capsys, monkeypatch):
    from agentzero import data

    def split_with_twin(examples, **kwargs):
        train, test = split_examples(examples, **kwargs)
        return train + [replace(test[0], id="twin", question="Same thing, other words")], test

    monkeypatch.setattr(data, "split_examples", split_with_twin)
    assert main(["learn", "--rounds", "1"]) == 0
    assert "left out 1 training question" in capsys.readouterr().out
    (path,) = (cli_env / "runs").glob("*_learn/memory.db")
    assert "twin" not in [e.id for e in ExperienceStore(path).all()]
