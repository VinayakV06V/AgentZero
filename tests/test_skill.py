"""Tests for the marketplace skill in skill/agentzero (a standalone script, loaded by path)."""

import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent / "skill"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


az = load("skill_agentzero", SKILL / "agentzero" / "scripts" / "agentzero.py")
demo = load("skill_demo_db", SKILL / "agentzero" / "scripts" / "demo_db.py")
packer = load("skill_build_zip", SKILL / "build_zip.py")


@pytest.fixture
def shop(tmp_path):
    return str(demo.build(tmp_path / "shop.sqlite"))


@pytest.fixture
def mem(tmp_path):
    return az.Memory(tmp_path / "mem" / "memory.sqlite")


def test_demo_db_is_the_same_every_time(tmp_path):
    a = demo.build(tmp_path / "a.sqlite")
    b = demo.build(tmp_path / "b.sqlite")
    q = "SELECT COUNT(*), SUM(quantity) FROM order_items"
    assert sqlite3.connect(a).execute(q).fetchone() == sqlite3.connect(b).execute(q).fetchone()


def test_schema_lists_tables_keys_and_samples(shop):
    text = az.describe_schema(shop)
    assert "TABLE customers  (20 rows)" in text
    assert "FOREIGN KEY customer_id -> customers.id" in text
    assert "sample rows:" in text


def test_query_returns_rows_and_limit(shop):
    cols, rows, more = az.run_query(shop, "SELECT id FROM orders ORDER BY id", limit=5)
    assert cols == ["id"] and [r[0] for r in rows] == [1, 2, 3, 4, 5] and more
    _, rows, more = az.run_query(shop, "SELECT COUNT(*) FROM customers")
    assert rows == [(20,)] and not more


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "UPDATE customers SET name = 'x'",
    "DROP TABLE orders",
    "WITH x AS (SELECT 1) DELETE FROM orders",
    "SELECT 1; DROP TABLE orders",
    "SELECT * FROM pragma_table_info('orders')",
    "ATTACH DATABASE 'other.db' AS o",
    "",
])
def test_query_refuses_anything_but_reading(shop, sql):
    with pytest.raises(az.QueryError):
        az.run_query(shop, sql)
    assert sqlite3.connect(shop).execute("SELECT COUNT(*) FROM orders").fetchone() == (120,)


def test_query_timeout(shop):
    endless = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c"
    with pytest.raises(az.QueryError, match="longer than"):
        az.run_query(shop, endless, timeout=0.2)


def test_missing_database(tmp_path):
    with pytest.raises(az.QueryError, match="no database file"):
        az.run_query(str(tmp_path / "none.db"), "SELECT 1")


def test_memory_remember_similar_and_forget(shop, mem):
    a = mem.remember(shop, "How many orders came from each city?", "SELECT 1")
    mem.remember(shop, "Which product sold the most units?", "SELECT 2")
    assert mem.remember(shop, "how many orders came from each city?", "SELECT 3") == a
    hits = mem.similar(shop, "Number of orders for each city")
    assert hits[0][0] == a and hits[0][3] == "SELECT 3"
    assert mem.similar(shop, "zebra giraffe") == []
    n = mem.note(shop, "status A means active")
    assert mem.notes(shop)[0][2] == "status A means active"
    assert mem.forget(f"n{n}") and mem.forget(str(a)) and not mem.forget("999")
    assert len(mem.solved()) == 1 and mem.notes() == []


def test_same_database_ranks_first(tmp_path, mem):
    mem.remember("/a/other.db", "total sales per city", "SELECT 'other'")
    mem.remember("/b/shop.db", "total sales for each city", "SELECT 'shop'")
    assert mem.similar("/c/shop.db", "total sales per city")[0][3] == "SELECT 'shop'"


def test_cli_remember_refuses_broken_sql(shop, tmp_path, capsys):
    m = str(tmp_path / "m.sqlite")
    assert az.main(["--memory", m, "remember", shop, "q", "SELECT nope FROM orders"]) == 1
    assert "no such column" in capsys.readouterr().out
    assert az.main(["--memory", m, "remember", shop, "how many customers",
                    "SELECT COUNT(*) FROM customers"]) == 0
    assert az.main(["--memory", m, "similar", shop, "count the customers"]) == 0
    assert "SELECT COUNT(*) FROM customers" in capsys.readouterr().out


def test_cli_query_prints_table(shop, capsys):
    assert az.main(["query", shop, "SELECT name FROM products WHERE price > 1000"]) == 0
    out = capsys.readouterr().out
    assert "Backpack" in out and "2 row(s)" in out


def test_package_has_no_links_and_builds(tmp_path):
    assert packer.problems() == []
    out = packer.build(out=tmp_path / "skill.zip")
    names = zipfile.ZipFile(out).namelist()
    assert "agentzero/SKILL.md" in names
    assert "agentzero/scripts/agentzero.py" in names
    assert not any("__pycache__" in n for n in names)


def test_packer_catches_links_and_missing_fields(tmp_path):
    root = tmp_path / "agentzero"
    root.mkdir()
    (root / "SKILL.md").write_text("---\nname: x\n---\nsee https://example.com\n")
    issues = packer.problems(root)
    assert "SKILL.md front matter has no description" in issues
    assert "SKILL.md links to a website" in issues


def test_export_import_moves_memory_without_duplicates(shop, tmp_path):
    first = az.Memory(tmp_path / "one.sqlite")
    first.remember(shop, "How many customers?", "SELECT COUNT(*) FROM customers")
    first.note(shop, "status A means active")
    out = tmp_path / "agentzero-memory.json"
    assert first.export(out) == (1, 1)

    second = az.Memory(tmp_path / "two.sqlite")
    assert second.load(out) == (1, 1)
    assert second.load(out) == (0, 0)
    assert second.similar(shop, "count customers")[0][3] == "SELECT COUNT(*) FROM customers"
    assert second.notes(shop)[0][2] == "status A means active"

    first.remember(shop, "How many customers?", "SELECT COUNT(id) FROM customers")
    first.export(out)
    assert second.load(out) == (1, 0)  # changed SQL updates the old entry
    assert len(second.solved()) == 1


@pytest.mark.parametrize("content", ["{}", "not json", '{"format": "other"}'])
def test_import_rejects_other_files(tmp_path, content):
    bad = tmp_path / "bad.json"
    bad.write_text(content)
    with pytest.raises(az.QueryError):
        az.Memory(tmp_path / "m.sqlite").load(bad)


def test_cli_export_and_import(shop, tmp_path, capsys):
    m1, m2 = str(tmp_path / "a.sqlite"), str(tmp_path / "b.sqlite")
    out = str(tmp_path / "mem.json")
    az.main(["--memory", m1, "note", shop, "orders have no city"])
    assert az.main(["--memory", m1, "export", out]) == 0
    assert az.main(["--memory", m2, "import", out]) == 0
    assert "1 new note" in capsys.readouterr().out
    assert az.main(["--memory", m2, "import", str(tmp_path / "missing.json")]) == 1


# ---------------------------------------------------------------- never harm the user's files


def run_script(name, *args, cwd=None, **env):
    return subprocess.run(
        [sys.executable, str(SKILL / "agentzero" / "scripts" / name), *map(str, args)],
        capture_output=True, cwd=cwd, env={**os.environ, **env}, check=False)


def test_demo_db_never_replaces_an_existing_file(tmp_path):
    mine = tmp_path / "shop.sqlite"
    mine.write_bytes(b"my real shop data")
    result = run_script("demo_db.py", cwd=tmp_path)
    assert result.returncode == 1 and b"already exists" in result.stdout
    assert mine.read_bytes() == b"my real shop data"


def test_export_never_overwrites_another_file(shop, tmp_path, capsys):
    before = Path(shop).read_bytes()
    m = str(tmp_path / "m.sqlite")
    assert az.main(["--memory", m, "export", shop]) == 1
    assert "not an AgentZero memory file" in capsys.readouterr().out
    assert Path(shop).read_bytes() == before


def test_memory_option_refuses_a_normal_database(shop, tmp_path, capsys):
    before = Path(shop).read_bytes()
    assert az.main(["--memory", shop, "memory"]) == 1
    assert "not an AgentZero memory file" in capsys.readouterr().out
    assert Path(shop).read_bytes() == before

    text = tmp_path / "notes.txt"
    text.write_text("plain text, not a database " * 50)
    assert az.main(["--memory", str(text), "memory"]) == 1


# ---------------------------------------------------------------- import keeps the newest answer


def memory_file(path, sql, created=None, exported="2026-01-01T10:00:00"):
    item = {"db": "shop.sqlite", "question": "How many customers?", "sql": sql}
    if created:
        item["created"] = created
    path.write_text(json.dumps({"format": az.MEMORY_FORMAT, "exported": exported,
                                "solved": [item], "notes": []}))
    return path


def test_import_does_not_undo_a_newer_correction(shop, mem, tmp_path):
    mem.remember(shop, "How many customers?", "SELECT 'corrected'")
    # a file from version 1.1.0 has no date per answer, only the date it was saved
    assert mem.load(memory_file(tmp_path / "old.json", "SELECT 'wrong'")) == (0, 0)
    assert mem.solved()[0][3] == "SELECT 'corrected'"
    newer = memory_file(tmp_path / "new.json", "SELECT 'newest'", created="2099-01-01T10:00:00")
    assert mem.load(newer) == (1, 0)
    assert mem.solved()[0][3] == "SELECT 'newest'"


def test_import_keeps_the_original_date(tmp_path, mem):
    mem.load(memory_file(tmp_path / "a.json", "SELECT 1", created="2026-03-04T05:06:07"))
    out = tmp_path / "b.json"
    mem.export(out)
    assert json.loads(out.read_text(encoding="utf-8"))["solved"][0]["created"] == (
        "2026-03-04T05:06:07")


@pytest.mark.parametrize("solved, notes", [
    (None, None), ("text", 5), (["x", None], ["y"]),
    ([{"db": "a", "question": 5, "sql": "s"}], [{"db": "a", "text": 7}]),
])
def test_import_skips_damaged_entries(tmp_path, mem, solved, notes):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"format": az.MEMORY_FORMAT, "solved": solved, "notes": notes}))
    assert mem.load(path) == (0, 0)


# ---------------------------------------------------------------- languages, schema, queries


def test_output_works_on_a_windows_code_page(tmp_path):
    db = tmp_path / "hindi.db"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE t (n TEXT); INSERT INTO t VALUES ('नमस्ते ₹');")
    con.close()
    result = run_script("agentzero.py", "query", db, "SELECT n FROM t",
                        PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
    assert result.returncode == 0
    assert "नमस्ते ₹" in result.stdout.decode("utf-8")


@pytest.mark.parametrize("saved, asked", [
    ("शहर के अनुसार ऑर्डर", "हर शहर के ऑर्डर"),
    ("Umsatz für Köln", "Köln Umsatz gesamt"),
    ("заказы по городам", "все заказы"),
])
def test_similar_works_in_other_languages(shop, mem, saved, asked):
    mem.remember(shop, saved, "SELECT 1")
    assert len(mem.similar(shop, asked)) == 1


def test_schema_shows_views_and_implicit_foreign_keys(tmp_path):
    db = tmp_path / "v.db"
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE city (code TEXT PRIMARY KEY, name TEXT); INSERT INTO city VALUES ('P','Pune');"
        "CREATE TABLE shop (id INT, city TEXT REFERENCES city);"
        "CREATE VIEW names AS SELECT name FROM city;"
        "CREATE VIEW broken AS SELECT nope FROM city;")
    con.close()
    text = az.describe_schema(str(db))
    assert "VIEW names" in text and "Pune" in text.split("VIEW names")[1]
    assert "FOREIGN KEY city -> city.code" in text
    assert "VIEW broken  (cannot be read" in text


def test_schema_of_a_file_that_is_not_a_database(tmp_path, capsys):
    bad = tmp_path / "bad.db"
    bad.write_text("not a database " * 100)
    assert az.main(["schema", str(bad)]) == 1
    assert "error: file is not a database" in capsys.readouterr().out


@pytest.mark.parametrize("sql", [
    "SELECT(1)", "-- count\nSELECT 1", "/* a\nb */ SELECT 1", "SELECT*FROM (SELECT 1)", "select 1;",
])
def test_query_accepts_every_way_to_write_a_select(shop, sql):
    assert az.run_query(shop, sql)[1] == [(1,)]


def test_note_needs_an_existing_database(tmp_path, capsys):
    m = str(tmp_path / "m.sqlite")
    assert az.main(["--memory", m, "note", str(tmp_path / "typo.db"), "a fact"]) == 1
    assert "no database file" in capsys.readouterr().out


def test_packer_leaves_out_personal_files(tmp_path):
    for name in ("SKILL.md", "agentzero-memory.json", "mine.sqlite3", "mine.db"):
        (tmp_path / name).write_text("x")
    assert [p.name for p in packer.files(tmp_path)] == ["SKILL.md"]


def test_schema_does_not_hang_on_a_slow_view(tmp_path, monkeypatch):
    monkeypatch.setattr(az, "VIEW_SECONDS", 0.1)
    db = tmp_path / "slow.db"
    con = sqlite3.connect(db)
    con.execute("CREATE VIEW slow AS WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c)"
                " SELECT COUNT(*) AS n FROM c")
    con.close()
    text = az.describe_schema(str(db))
    assert "VIEW slow" in text and "sample rows: not shown (interrupted)" in text
