"""Tests for the whole agent, with a small database and a fake LLM."""

import sqlite3
from pathlib import Path

import pytest
from langchain_core.language_models import FakeListChatModel
from sqlalchemy import Engine

from app.agent.graph import AgentState, QueryFailedError, ask
from app.agent.nodes import CannotAnswerError, UnsafeSQLError
from app.db import get_readonly_engine

ROUTE = '{"path": "sql", "frequency": "month", "periods": null}'
ANSWER = '{"summary": "Done.", "chart_type": "bar"}'
SALES_SQL = "SELECT city, amount FROM sales ORDER BY amount DESC"


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    """A small database with one table."""
    path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE sales (city TEXT, amount REAL);
        INSERT INTO sales VALUES ('Pune', 10), ('Delhi', 30), ('Mumbai', 20);
        """
    )
    connection.close()
    return get_readonly_engine(path)


def run(engine: Engine, *replies: str) -> AgentState:
    """Ask a question; the fake LLM chooses SQL, then gives these replies."""
    llm = FakeListChatModel(responses=[ROUTE, *replies])
    return ask("Sales by city?", engine, llm)


def test_answers_a_question(engine: Engine) -> None:
    state = run(
        engine, SALES_SQL, '{"summary": "Delhi sold the most.", "chart_type": "bar"}'
    )
    assert state["sql"] == SALES_SQL
    assert [row["city"] for row in state["result"].rows] == ["Delhi", "Mumbai", "Pune"]
    assert state["summary"] == "Delhi sold the most."
    assert state["chart_type"] == "bar"
    assert state["attempts"] == 1


def test_unsafe_sql_stops_the_agent(engine: Engine) -> None:
    with pytest.raises(UnsafeSQLError):
        run(engine, "DROP TABLE sales")


def test_question_without_data_stops_the_agent(engine: Engine) -> None:
    with pytest.raises(CannotAnswerError):
        run(engine, "CANNOT_ANSWER: No weather data.")


def test_empty_result_has_a_clear_summary(engine: Engine) -> None:
    state = run(engine, "SELECT * FROM sales WHERE amount > 100")
    assert state["summary"] == "No matching data was found."
    assert state["chart_type"] == "table"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(amount) AS total FROM sales",  # a single value
        "SELECT city, UPPER(city) AS upper_city FROM sales",  # no numbers
    ],
)
def test_uses_a_table_when_a_chart_makes_no_sense(engine: Engine, sql: str) -> None:
    state = run(engine, sql, '{"summary": "Done.", "chart_type": "pie"}')
    assert state["chart_type"] == "table"


@pytest.mark.parametrize(
    "reply", ["not json", '{"summary": "Hi", "chart_type": "volcano"}']
)
def test_keeps_the_rows_when_the_summary_is_unusable(
    engine: Engine, reply: str
) -> None:
    state = run(engine, SALES_SQL, reply)
    assert state["summary"] == "The query returned 3 rows."
    assert state["chart_type"] == "table"
    assert len(state["result"].rows) == 3


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["2021", "2022", "2023"], "line"),
        (["2023-01", "2023-02", "2023-03"], "line"),
        (["2023", "2021", "2022"], "bar"),  # ranked by amount, not by time
        (["Delhi", "Mumbai", "Pune"], "bar"),
    ],
)
def test_uses_a_line_for_values_over_time(
    engine: Engine, values: list[str], expected: str
) -> None:
    rows = " UNION ALL ".join(f"SELECT '{v}' AS label, 5 AS total" for v in values)
    state = run(engine, rows, '{"summary": "Done.", "chart_type": "bar"}')
    assert state["chart_type"] == expected


class RecordingLLM(FakeListChatModel):
    """A fake LLM that remembers the messages it was sent."""

    seen: list[str] = []

    def _call(self, messages, *args, **kwargs) -> str:
        self.seen.append("\n".join(message.text for message in messages))
        return super()._call(messages, *args, **kwargs)


@pytest.mark.parametrize(
    ("bad_sql", "error"),
    [
        ("SELECT town FROM sales", "no such column: town"),  # fails when it runs
        ("SELECT FROM WHERE", "SQL syntax error"),  # fails the check
    ],
)
def test_sends_the_error_back_and_fixes_the_query(
    engine: Engine, bad_sql: str, error: str
) -> None:
    llm = RecordingLLM(responses=[ROUTE, bad_sql, SALES_SQL, ANSWER], seen=[])
    state = ask("Sales by city?", engine, llm)
    assert state["attempts"] == 2
    assert state["sql"] == SALES_SQL
    assert len(state["result"].rows) == 3
    assert bad_sql in llm.seen[2] and error in llm.seen[2]


def test_can_succeed_on_the_third_try(engine: Engine) -> None:
    state = run(engine, "SELECT a FROM sales", "SELEC 1", SALES_SQL, ANSWER)
    assert state["attempts"] == 3
    assert state["summary"] == "Done."


def test_gives_up_after_three_tries(engine: Engine) -> None:
    llm = RecordingLLM(
        responses=[ROUTE, *(f"SELECT {name} FROM sales" for name in "abc")], seen=[]
    )
    with pytest.raises(QueryFailedError, match="after 3 tries.*no such column: c"):
        ask("Sales by city?", engine, llm)
    assert len(llm.seen) == 4  # choosing the path, then 3 queries


def test_a_fix_is_also_checked_for_safety(engine: Engine) -> None:
    with pytest.raises(UnsafeSQLError):
        run(engine, "SELECT town FROM sales", "DROP TABLE sales")
