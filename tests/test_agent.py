import pytest

from agentzero.agent import SYSTEM_PROMPT, SQLAgent, build_prompt, extract_sql
from agentzero.cli import main
from agentzero.data import db_file, download_spider
from agentzero.llm import LLM, FakeProvider

# ---------------------------------------------------------------- extract_sql


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("```sql\nSELECT count(*) FROM singer;\n```", "SELECT count(*) FROM singer"),
        ("```\nSELECT name FROM singer\n```", "SELECT name FROM singer"),
        ("SELECT name\n  FROM singer\n  WHERE age > 30", "SELECT name FROM singer WHERE age > 30"),
        (
            "Here is the query:\n```sql\nSELECT 1;\n```\nIt counts things.",
            "SELECT 1",
        ),
        ("We select the names like this: SELECT name FROM t", "SELECT name FROM t"),
        ("select name from t; select 2", "select name from t"),
        (
            "```sql\nWITH x AS (SELECT 1 AS a) SELECT a FROM x\n```",
            "WITH x AS (SELECT 1 AS a) SELECT a FROM x",
        ),
    ],
)
def test_extract_sql(reply, expected):
    assert extract_sql(reply) == expected


@pytest.mark.parametrize(
    "reply, expected",
    [
        # a comment must not swallow the rest of the query when lines are joined
        ("```sql\nSELECT n -- the name\nFROM t\n```", "SELECT n FROM t"),
        ("```sql\nSELECT n /* the\nname */ FROM t; -- done; bye\n```", "SELECT n FROM t"),
        # text inside quotes is data: keep it exactly
        ("SELECT id FROM t WHERE n = 'a;b'", "SELECT id FROM t WHERE n = 'a;b'"),
        ("SELECT id FROM t WHERE n = 'x  y'", "SELECT id FROM t WHERE n = 'x  y'"),
        ("SELECT id FROM t WHERE n = 'it''s -- ok'; SELECT 2",
         "SELECT id FROM t WHERE n = 'it''s -- ok'"),
        ('SELECT "a;  b" FROM t', 'SELECT "a;  b" FROM t'),
    ],
)
def test_extract_sql_respects_quotes_and_comments(reply, expected):
    assert extract_sql(reply) == expected


# ---------------------------------------------------------------- prompt


def test_prompt_has_schema_and_question_but_no_lessons_by_default():
    prompt = build_prompt("How many?", "CREATE TABLE t (a INT);")
    assert "CREATE TABLE t" in prompt and "How many?" in prompt
    assert "Lessons" not in prompt
    assert prompt.index("schema") < prompt.index("Question")


def test_prompt_includes_lessons_when_given():
    prompt = build_prompt("Q", "S", lessons=["when counting, use count(*)"])
    assert "- when counting, use count(*)" in prompt


# ---------------------------------------------------------------- agent


def test_agent_sends_schema_and_returns_clean_sql(fake_spider, tmp_path):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop",), base_url=fake_spider.as_uri())
    fake = FakeProvider(default="```sql\nSELECT count(*) FROM product;\n```")
    agent = SQLAgent(LLM(fake, "m"))

    result = agent.answer("How many products?", db_file(data_dir, "shop"))

    assert result.sql == "SELECT count(*) FROM product"
    assert "CREATE TABLE product" in result.prompt
    assert fake.calls == [result.prompt]
    assert "SQLite" in SYSTEM_PROMPT


# ---------------------------------------------------------------- CLI


@pytest.fixture
def cli_env(fake_spider, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))
    return data_dir


def test_ask_with_question_and_db(cli_env, capsys):
    assert main(["ask", "How many products?", "--db", "shop"]) == 0
    out = capsys.readouterr().out
    assert "agent SQL:   SELECT 1" in out
    assert "correct SQL" not in out


def test_ask_with_example_shows_correct_sql(cli_env, capsys):
    assert main(["ask", "--example", "shop-0000"]) == 0
    out = capsys.readouterr().out
    assert "How many products are there?" in out
    assert "correct SQL: SELECT count(*) FROM product" in out
    # fake model answers "SELECT 1"; the shop has 2 products, so the grader says FAIL
    assert "result:      FAIL (wrong_rows)" in out


def test_ask_unknown_db_is_a_clear_error(cli_env, capsys):
    assert main(["ask", "Q", "--db", "nope"]) == 1
    assert "not found" in capsys.readouterr().out


def test_ask_without_arguments_shows_usage(cli_env, capsys):
    assert main(["ask"]) == 2
    assert "usage" in capsys.readouterr().out


def test_cli_ask_example_without_data_is_a_clear_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(tmp_path / "empty"))
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    assert main(["ask", "--example", "shop-0000"]) == 1
    assert "agentzero data" in capsys.readouterr().out
