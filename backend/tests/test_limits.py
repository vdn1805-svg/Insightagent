"""Tests for the limits that stop dangerous queries."""

import sqlite3
import time
from pathlib import Path

import pytest
from langchain_core.language_models import FakeListChatModel
from sqlalchemy import Engine

from app import db, guard
from app.agent.graph import QueryFailedError, ask
from app.agent.nodes import validate_sql

ENDLESS = (
    "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) "
    "SELECT COUNT(*) FROM n"
)


@pytest.fixture
def engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Engine:
    """A small database, with a short time limit to keep the tests fast."""
    monkeypatch.setattr(guard, "MAX_SECONDS", 0.3)
    path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE sales (city TEXT, amount REAL)")
    rows = [(f"City {i}", i) for i in range(2000)]
    connection.executemany("INSERT INTO sales VALUES (?, ?)", rows)
    connection.commit()
    connection.close()
    return db.get_readonly_engine(path)


@pytest.mark.parametrize(
    "sql",
    [
        ENDLESS,
        # Forgotten JOIN conditions: 8 billion combinations.
        "SELECT SUM(a.amount * b.amount * c.amount) FROM sales a, sales b, sales c",
        # Gives a first row at once, then never finishes the second.
        f"SELECT 1 UNION ALL SELECT * FROM ({ENDLESS})",
    ],
)
def test_a_slow_query_is_stopped(engine: Engine, sql: str) -> None:
    validate_sql(sql)  # it is a harmless-looking SELECT, so this check allows it
    start = time.monotonic()
    with pytest.raises(db.DatabaseError, match="took over 0.3 seconds"):
        db.run_query(engine, sql)
    assert time.monotonic() - start < 3


def test_the_connection_still_works_after_a_stop(engine: Engine) -> None:
    with pytest.raises(db.DatabaseError):
        db.run_query(engine, ENDLESS)
    time.sleep(0.4)  # the old deadline has passed and must not stop new queries
    result = db.run_query(engine, "SELECT COUNT(*) AS total FROM sales")
    assert result.rows == [{"total": 2000}]


def test_a_huge_value_is_refused(engine: Engine) -> None:
    with pytest.raises(db.DatabaseError, match="too big"):
        db.run_query(engine, "SELECT replace(printf('%.900000c', 'x'), 'x', 'xxxx')")


def test_a_huge_result_is_refused(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(db, "MAX_RESULT_BYTES", 10_000)
    assert db.run_query(engine, "SELECT city FROM sales LIMIT 10").rows
    with pytest.raises(db.DatabaseError, match="result is too large"):
        db.run_query(engine, "SELECT city FROM sales", max_rows=2000)


def test_a_normal_error_keeps_its_message(engine: Engine) -> None:
    with pytest.raises(db.DatabaseError, match="no such column: town"):
        db.run_query(engine, "SELECT town FROM sales")


def test_the_agent_can_replace_a_slow_query(engine: Engine) -> None:
    good = "SELECT MAX(amount) AS highest FROM sales"
    answer = '{"summary": "Done.", "chart_type": "table"}'
    llm = FakeListChatModel(responses=['{"path": "sql"}', ENDLESS, good, answer])
    state = ask("Highest amount?", engine, llm)
    assert state["attempts"] == 2
    assert state["result"].rows == [{"highest": 1999}]


def test_the_agent_gives_up_with_a_clear_message(engine: Engine) -> None:
    llm = FakeListChatModel(responses=['{"path": "sql"}', *[ENDLESS] * 3])
    with pytest.raises(QueryFailedError, match="took over 0.3 seconds"):
        ask("Count forever", engine, llm)
