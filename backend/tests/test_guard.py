"""Tests for the tables and functions that a query may use."""

import sqlite3
from pathlib import Path

import pytest
from langchain_core.language_models import FakeListChatModel
from sqlalchemy import Engine

from app import db
from app.agent.graph import ask
from app.agent.nodes import validate_sql


@pytest.fixture
def path(tmp_path: Path) -> Path:
    path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE sales (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, amount REAL);
        INSERT INTO sales (day, amount) VALUES ('2024-01-05', 10), ('2024-02-05', 30);
        CREATE TABLE "Order Items" (item TEXT);
        INSERT INTO "Order Items" VALUES ('Pen');
        """
    )
    connection.close()
    return path


@pytest.fixture
def engine(path: Path) -> Engine:
    return db.get_readonly_engine(path)


@pytest.mark.parametrize(
    ("sql", "blocked"),
    [
        ("SELECT name, sql FROM sqlite_master", "Table 'sqlite_master'"),
        ("SELECT * FROM SQLITE_SCHEMA", "Table 'sqlite_master'"),
        ("SELECT COUNT(*) FROM SQLite_Master", "(?i)Table 'sqlite_master'"),
        ("SELECT * FROM json_each('[1]')", "Table 'json_each'"),
        ("SELECT * FROM sqlite_sequence", "Table 'sqlite_sequence'"),
        ("SELECT file FROM pragma_database_list", "Table 'pragma_database_list'"),
        ("SELECT * FROM pragma_table_info('sales')", "Table 'pragma_table_info'"),
        # Hidden inside a harmless query
        (
            "SELECT amount FROM sales WHERE amount > (SELECT COUNT(*) FROM sqlite_master)",
            "Table 'sqlite_master'",
        ),
        (
            "WITH sales2 AS (SELECT name FROM sqlite_master) SELECT * FROM sales2",
            "Table 'sqlite_master'",
        ),
        ("SELECT load_extension('evil')", "Function 'load_extension'"),
        ("SELECT randomblob(10)", "Function 'randomblob'"),
        ("SELECT sqlite_version()", "Function 'sqlite_version'"),
        ("SELECT day REGEXP '(a+)+$' FROM sales", "(?i)Function 'regexp'"),
    ],
)
def test_blocks_attacks(engine: Engine, sql: str, blocked: str) -> None:
    validate_sql(sql)  # the text check alone lets all of these through
    with pytest.raises(db.DatabaseError, match=f"{blocked} may not be used"):
        db.run_query(engine, sql)


def test_blocks_changes_even_without_the_other_checks(path: Path) -> None:
    """The guard alone must stop a change, on a connection that could write."""
    from sqlalchemy import create_engine

    writable = create_engine("sqlite://", creator=lambda: sqlite3.connect(path))
    for sql in ("DELETE FROM sales", "DROP TABLE sales", "PRAGMA user_version = 5"):
        with pytest.raises(db.DatabaseError):
            db.run_query(writable, sql)
    assert db.run_query(writable, "SELECT COUNT(*) AS n FROM sales").rows == [{"n": 2}]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT strftime('%Y-%m', day) AS month, SUM(amount) FROM sales GROUP BY 1",
        "SELECT date(day, '+1 month'), julianday(day), CURRENT_DATE FROM sales",
        "SELECT Upper(day) || '!', ROUND(amount, 1), COALESCE(amount, 0) FROM SALES",
        "SELECT day FROM sales WHERE day LIKE '2024%' AND day GLOB '2024*'",
        "SELECT SUM(amount) OVER (ORDER BY day), LAG(amount) OVER (ORDER BY day) FROM sales",
        "SELECT s.day, i.item FROM sales AS s CROSS JOIN \"Order Items\" AS i",
        "WITH top AS (SELECT * FROM sales) SELECT day FROM top UNION SELECT item FROM \"Order Items\"",
        "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 5) SELECT x FROM n",
        "SELECT CASE WHEN amount > 20 THEN 'high' ELSE 'low' END, CAST(amount AS TEXT) FROM sales",
        "SELECT COUNT(*) FROM SALES",
        "SELECT COUNT(*) FROM (SELECT DISTINCT day FROM sales)",
        "WITH top AS (SELECT * FROM sales) SELECT COUNT(*) FROM top",
        "SELECT IIF(amount > 20, 1, 0), GROUP_CONCAT(day, ', ') FROM sales",
    ],
)
def test_normal_queries_still_work(engine: Engine, sql: str) -> None:
    assert db.run_query(engine, validate_sql(sql)).rows


def test_reading_the_schema_still_works_after_a_block(engine: Engine) -> None:
    with pytest.raises(db.DatabaseError):
        db.run_query(engine, "SELECT * FROM sqlite_master")
    assert {table.name for table in db.get_schema(engine)} >= {"sales", "Order Items"}


def test_the_agent_replaces_a_blocked_query(engine: Engine) -> None:
    answer = '{"summary": "Two sales.", "chart_type": "table"}'
    replies = [
        '{"path": "sql"}',
        "SELECT COUNT(*) FROM sqlite_master",
        "SELECT COUNT(*) AS n FROM sales",
        answer,
    ]
    state = ask("How many sales?", engine, FakeListChatModel(responses=replies))
    assert state["attempts"] == 2
    assert state["result"].rows == [{"n": 2}]
