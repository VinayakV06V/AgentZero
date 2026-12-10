"""Shared test fixtures: a tiny fake Spider folder, built fresh for each test (no download)."""

import json
import sqlite3

import pytest

QUESTIONS = [
    {"db_id": "shop", "question": "How many products are there?",
     "query": "SELECT count(*) FROM product"},
    {"db_id": "shop", "question": "List product names.", "query": "SELECT name FROM product"},
    {"db_id": "shop", "question": "What is the highest price?",
     "query": "SELECT max(price) FROM product"},
    {"db_id": "shop", "question": "Products under 10?",
     "query": "SELECT name FROM product WHERE price < 10"},
    {"db_id": "zoo", "question": "How many animals?", "query": "SELECT count(*) FROM animal"},
    {"db_id": "zoo", "question": "Name all animals.", "query": "SELECT name FROM animal"},
    {"db_id": "zoo", "question": "Oldest animal?",
     "query": "SELECT name FROM animal ORDER BY age DESC LIMIT 1"},
    {"db_id": "other", "question": "Not used.", "query": "SELECT 1"},
]


def _make_db(path, create, rows_sql):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute(create)
    con.executescript(rows_sql)
    con.commit()
    con.close()


@pytest.fixture
def fake_spider(tmp_path):
    """A folder laid out like a downloaded Spider: questions file + two small databases."""
    root = tmp_path / "source"
    root.mkdir()
    (root / "validation.json").write_text(json.dumps(QUESTIONS))
    _make_db(
        root / "database" / "shop" / "shop.sqlite",
        "CREATE TABLE product (id INTEGER PRIMARY KEY, name TEXT, price REAL)",
        "INSERT INTO product VALUES (1, 'pen', 2.5), (2, 'lamp', 30);",
    )
    _make_db(
        root / "database" / "zoo" / "zoo.sqlite",
        "CREATE TABLE animal (id INTEGER PRIMARY KEY, name TEXT, age INTEGER)",
        "INSERT INTO animal VALUES (1, 'tiger', 7), (2, 'owl', 3);",
    )
    return root
