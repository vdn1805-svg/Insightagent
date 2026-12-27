"""Tests for the forecast and unusual-rows paths, with a fake LLM."""

import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel
from sqlalchemy import Engine

from app import db
from app.agent import predict
from app.agent.graph import AgentState, QueryFailedError, ask
from app.agent.nodes import (
    InvalidSQLError,
    UnsafeSQLError,
    check_not_mixed,
    choose_path,
    tables_used,
)
from app.db import QueryResult, get_readonly_engine
from app.main import app, get_chat_model, get_database
from app.ml.anomalies import AnomalyError
from app.ml.timeseries import (
    SAMPLE_PATH,
    BadRowsError,
    TimeSeries,
    TimeSeriesError,
    load_sample,
)
from app.upload import load_csv
from samples.make_store_sales import make_orders

HISTORY = "SELECT order_date, SUM(amount) AS total_sales FROM store_sales GROUP BY 1"
ORDERS = "SELECT order_id, quantity, unit_price, amount FROM store_sales"


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A database with the sample shop, uploaded like a user would."""
    path = tmp_path_factory.mktemp("ml") / "test.sqlite"
    load_csv(path, SAMPLE_PATH.name, SAMPLE_PATH.read_bytes())
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE empty (day TEXT, amount REAL)")
    connection.close()
    return path


@pytest.fixture(scope="module")
def engine(database: Path) -> Engine:
    return get_readonly_engine(database)


def route(path: str, frequency: str = "month", periods: object = None) -> str:
    return json.dumps({"path": path, "frequency": frequency, "periods": periods})


def run(engine: Engine, *replies: str) -> AgentState:
    return ask("A question", engine, FakeListChatModel(responses=list(replies)))


# --- Choosing the path ---


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (route("forecast", "week", 2), ("forecast", "week", 2)),
        (f"```json\n{route('anomaly')}\n```", ("anomaly", "month", None)),
        ('{"path": "anomaly", "frequency": null}', ("anomaly", "month", None)),
        (route("forecast", "year", "a few"), ("forecast", "month", None)),
        ("I think this needs a forecast", ("sql", "month", None)),
        ('{"path": "magic"}', ("sql", "month", None)),
    ],
)
def test_reads_the_chosen_path(reply: str, expected: tuple) -> None:
    chosen = choose_path("?", FakeListChatModel(responses=[reply]))
    assert (chosen.path, chosen.frequency, chosen.periods) == expected


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        (HISTORY, ["store_sales"]),
        ('SELECT * FROM "my table" JOIN b ON 1 = 1', ["b", "my table"]),
        ("WITH x AS (SELECT * FROM a) SELECT * FROM x", ["a"]),
        ("SELECT * FROM (SELECT * FROM a) AS y", ["a"]),
    ],
)
def test_knows_which_tables_were_used(sql: str, expected: list[str]) -> None:
    assert tables_used(sql) == expected


MIXED = "SELECT day, x FROM sales_2024 UNION ALL SELECT day, x FROM sales_2025"


def test_unrelated_tables_are_not_mixed() -> None:
    with pytest.raises(InvalidSQLError, match="Do not combine"):
        check_not_mixed(MIXED, "Show unusual sales")
    # Fine if the user asks for it, or if there is only one table.
    check_not_mixed(MIXED, "Show unusual rows in Sales_2024 and sales_2025")
    check_not_mixed("SELECT a FROM t UNION SELECT b FROM t", "Show unusual rows")
    check_not_mixed(ORDERS, "Show unusual orders")


def test_the_agent_repairs_a_mixed_query(engine: Engine) -> None:
    mixed = f"{ORDERS} UNION ALL SELECT 1, 1, 1, amount FROM empty"
    state = run(engine, route("anomaly"), mixed, ORDERS)
    assert state["attempts"] == 2
    assert state["notes"] == ["Data used: store_sales."]


# --- Forecasts ---


def test_forecasts_next_month(engine: Engine) -> None:
    # The LLM is asked only twice. The forecast and summary come from code.
    state = run(engine, route("forecast", periods=1), HISTORY)
    [row] = state["result"].rows
    assert row["month"] == "2026-12"
    assert row["likely_low"] < row["predicted"] < row["likely_high"]
    assert state["result"].columns[-1] == "predicted"  # the chart draws this one
    assert "total sales for December 2026" in state["summary"]
    assert f"{row['predicted']:,.0f}" in state["summary"]
    assert set(state["forecast"].scores) == {"Baseline", "XGBoost", "Prophet"}


def test_fixes_a_query_with_the_wrong_columns(engine: Engine) -> None:
    three = "SELECT order_date, city, amount FROM store_sales"
    state = run(engine, route("forecast", "week", 2), three, HISTORY)
    assert state["attempts"] == 2
    assert [row["week"] for row in state["result"].rows] == ["2026-11-30", "2026-12-07"]


def test_gives_up_if_the_dates_stay_wrong(engine: Engine) -> None:
    bad = "SELECT city, amount FROM store_sales"
    with pytest.raises(QueryFailedError, match="after 3 tries.*is not a date"):
        run(engine, route("forecast"), bad, bad, bad)


@pytest.mark.parametrize(
    ("sql", "message"),
    [
        ("SELECT day, amount FROM empty", "no rows with both"),
        (f"{HISTORY} LIMIT 40", "at least 24 full months.*Data used: store_sales"),
    ],
)
def test_explains_when_there_is_too_little_data(
    engine: Engine, sql: str, message: str
) -> None:
    with pytest.raises(TimeSeriesError, match=message):
        run(engine, route("forecast"), sql)


@pytest.mark.parametrize("path", ["forecast", "anomaly"])
def test_unsafe_sql_is_blocked_on_every_path(engine: Engine, path: str) -> None:
    with pytest.raises(UnsafeSQLError):
        run(engine, route(path), "DELETE FROM store_sales")


def test_too_many_rows_are_not_silently_cut() -> None:
    data = QueryResult(["day", "x"], [{"day": "2024-01-01", "x": 1}], truncated=True)
    with pytest.raises(BadRowsError, match="Group the rows by day"):
        predict.read_series(data, "day")


@pytest.mark.parametrize(
    ("asked", "periods", "expected"),
    [
        ("month", None, None),
        ("month", 2, 2),
        ("month", 0, 1),
        ("month", 60, 12),
        ("day", 45, 2),  # the data is monthly, so 45 days become 2 months
    ],
)
def test_chooses_how_far_to_forecast(
    asked: str, periods: int | None, expected: int | None
) -> None:
    monthly = TimeSeries(pd.Series(dtype=float), "month")
    horizon, notes = predict.choose_horizon(monthly, asked, periods)
    assert horizon == expected
    assert bool(notes) == (periods == 60)


# --- Unusual rows ---


def test_finds_the_hidden_orders(engine: Engine) -> None:
    state = run(engine, route("anomaly"), ORDERS)
    _, hidden = make_orders()
    assert {row["order_id"] for row in state["result"].rows} == hidden
    # The reason comes first, so it is visible without scrolling.
    assert state["result"].columns[0] == "why_unusual"
    assert all(row["why_unusual"] for row in state["result"].rows)
    # All 8,263 rows were checked, not only the 500 that a table can show.
    assert state["summary"] == (
        "Found 8 unusual rows in 8,263 rows checked by quantity, unit price, amount."
    )


def test_says_when_nothing_is_unusual(engine: Engine) -> None:
    normal = f"{ORDERS} WHERE quantity <= 3 AND amount = quantity * unit_price"
    state = run(engine, route("anomaly"), normal)
    assert state["result"].rows == []
    assert state["summary"].startswith("Nothing unusual was found")


def test_explains_when_there_are_too_few_rows(engine: Engine) -> None:
    with pytest.raises(AnomalyError, match="at least 50 rows.*Data used: store_sales"):
        run(engine, route("anomaly"), f"{ORDERS} LIMIT 10")


# --- The API ---


def test_the_api_returns_both(database: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "ensure_database", lambda: database)
    app.dependency_overrides[get_database] = lambda: database

    def post(*replies: str):
        llm = FakeListChatModel(responses=list(replies))
        app.dependency_overrides[get_chat_model] = lambda: llm
        return client.post("/ask", json={"question": "?"})

    try:
        with TestClient(app) as client:
            forecast = post(route("forecast", "week", 2), HISTORY)
            daily = post(route("forecast", "day"), HISTORY)
            unusual = post(route("anomaly"), ORDERS)
            too_short = post(route("forecast"), f"{HISTORY} LIMIT 40")
    finally:
        app.dependency_overrides.clear()
    assert forecast.status_code == 200
    assert forecast.json()["chart_type"] == "line"
    assert len(forecast.json()["rows"]) == 2
    details = forecast.json()["forecast"]
    assert (details["measure"], details["frequency"]) == ("total_sales", "week")
    assert len(details["history"]) == 52
    assert details["history"][-1]["period"] == "2026-11-23"
    assert [score["chosen"] for score in details["scores"]].count(True) == 1
    assert forecast.json()["notes"][0] == "Data used: store_sales."
    assert "Left out the incomplete week" in forecast.json()["notes"][1]

    # Only XGBoost forecasts, which win for days, come with reasons.
    [chosen] = [s for s in daily.json()["forecast"]["scores"] if s["chosen"]]
    assert chosen["model"] == "XGBoost"
    assert daily.json()["forecast"]["reasons"][0].startswith("The trend is rising")
    assert details["reasons"] == []

    assert unusual.status_code == 200
    assert unusual.json()["path"] == "anomaly"
    assert len(unusual.json()["rows"]) == 8
    assert too_short.status_code == 422
    assert "at least 24 full months" in too_short.json()["detail"]


def test_sample_is_unchanged_by_the_database(engine: Engine) -> None:
    """Totals fetched with SQL must equal totals read from the file."""
    result = db.run_query(engine, HISTORY, predict.MAX_ML_ROWS)
    from_sql = predict.read_series(result, "month").values
    assert from_sql.tolist() == load_sample("month").values.tolist()
