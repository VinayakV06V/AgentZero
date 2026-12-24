import sqlite3

import pytest

from agentzero.grader import (
    EMPTY,
    PASS,
    SQL_ERROR,
    TIMEOUT,
    WRONG_ROWS,
    grade,
    rows_match,
    run_query,
)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "school.sqlite"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE student (id INTEGER PRIMARY KEY, name TEXT, age INTEGER, grade REAL);
        INSERT INTO student VALUES
            (1, 'Asha', 20, 8.5), (2, 'Ravi', 22, 7.0), (3, 'Meera', 21, 9.0), (4, 'Kabir', 22, 6.5);
        """
    )
    con.commit()
    con.close()
    return path


def test_same_query_passes(db):
    assert grade("SELECT name FROM student", "SELECT name FROM student", db).passed


def test_different_wording_same_rows_passes(db):
    g = grade(
        "SELECT name FROM student WHERE age >= 22",
        "SELECT name FROM student WHERE age = 22",
        db,
    )
    assert g.status == PASS


def test_row_order_ignored_without_order_by(db):
    g = grade("SELECT name FROM student ORDER BY name", "SELECT name FROM student", db)
    assert g.passed


def test_row_order_matters_with_order_by(db):
    g = grade(
        "SELECT name FROM student ORDER BY age ASC, id",
        "SELECT name FROM student ORDER BY age DESC, id",
        db,
    )
    assert g.status == WRONG_ROWS
    assert g.detail == "right rows, wrong order"


def test_wrong_rows_keeps_samples(db):
    g = grade("SELECT name FROM student WHERE age > 21", "SELECT name FROM student", db)
    assert g.status == WRONG_ROWS
    assert g.detail == "expected 4 row(s), got 2"
    assert len(g.expected_sample) == 4 and len(g.got_sample) == 2


def test_duplicates_count(db):
    g = grade("SELECT DISTINCT age FROM student", "SELECT age FROM student", db)
    assert g.status == WRONG_ROWS


def test_float_and_int_are_equal(db):
    assert grade("SELECT 2.0", "SELECT 2", db).passed
    assert grade("SELECT avg(age) FROM student", "SELECT 21.25", db).passed


def test_sql_error_keeps_message(db):
    g = grade("SELECT nme FROM student", "SELECT name FROM student", db)
    assert g.status == SQL_ERROR
    assert "no such column" in g.detail


def test_two_statements_is_an_error(db):
    g = grade("SELECT 1; SELECT 2", "SELECT 1", db)
    assert g.status == SQL_ERROR


def test_empty_sql(db):
    assert grade("  ", "SELECT 1", db).status == EMPTY


def test_slow_query_times_out(db):
    forever = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT count(*) FROM c"
    )
    g = grade(forever, "SELECT 1", db, timeout_s=0.2)
    assert g.status == TIMEOUT


def test_database_is_read_only(db):
    g = grade("DELETE FROM student", "SELECT 1", db)
    assert g.status == SQL_ERROR
    assert len(run_query(db, "SELECT * FROM student")) == 4


def test_rows_match_helper():
    assert rows_match([(1,), (2,)], [(2,), (1,)], ordered=False)
    assert not rows_match([(1,), (2,)], [(2,), (1,)], ordered=True)
    assert not rows_match([(1,)], [(1,), (1,)], ordered=False)


# ---------------------------------------------------------------- safety and odd data


@pytest.mark.parametrize("sql", ["ATTACH '{new}' AS o", "VACUUM INTO '{new}'"])
def test_a_query_can_never_create_a_file(db, tmp_path, sql):
    new = tmp_path / "new.sqlite"
    g = grade(sql.format(new=new.as_posix()), "SELECT 1", db)
    assert g.status == SQL_ERROR
    assert not new.exists()


def test_text_that_is_not_utf8_can_be_read(db):
    con = sqlite3.connect(db)
    con.execute("INSERT INTO student VALUES (5, CAST(x'4AFC72' AS TEXT), 23, 5.0)")
    con.commit()
    con.close()
    assert grade("SELECT name FROM student", "SELECT name FROM student", db).passed


def test_order_by_inside_a_subquery_does_not_fix_the_order(db):
    gold = "SELECT name FROM student WHERE id IN (SELECT id FROM student ORDER BY age LIMIT 2)"
    assert grade("SELECT name FROM student WHERE age < 22 ORDER BY name DESC", gold, db).passed
    # an ORDER BY of the whole query still counts, also next to brackets and quotes
    ordered = "SELECT name FROM student WHERE name != ')' AND id IN (1, 2, 3) ORDER BY age"
    assert grade(ordered + " DESC", ordered, db).detail == "right rows, wrong order"


def test_database_path_with_special_characters(db, tmp_path):
    odd = tmp_path / "50% #1.sqlite"
    odd.write_bytes(db.read_bytes())
    assert run_query(odd, "SELECT COUNT(*) FROM student") == [(4,)]
