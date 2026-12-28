"""Tests for the lists of values that help the LLM to write correct filters."""

import sqlite3
from pathlib import Path

import pytest

from app import db
from app.agent.prompts import format_schema


@pytest.fixture
def table(tmp_path: Path) -> db.TableInfo:
    path = tmp_path / "shop.sqlite"
    connection = sqlite3.connect(path)
    connection.execute(
        'CREATE TABLE orders (id INTEGER, "order status" TEXT, note TEXT, '
        "customer TEXT, firstName VARCHAR(20), contact_email TEXT, backup TEXT)"
    )
    connection.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (
                number,
                ["paid", "open", None][number % 3],
                f"note {number}",
                ["Asha", "Ravi"][number % 2],
                ["Meera", "Imran"][number % 2],
                "a@example.com",
                ["none", "b@example.com"][number % 2],
            )
            for number in range(30)
        ],
    )
    connection.commit()
    connection.close()
    engine = db.get_readonly_engine(path)
    yield db.get_table_info(engine, "orders")
    engine.dispose()


def test_categories_are_found(table: db.TableInfo) -> None:
    assert table.categories["order status"] == ["open", "paid"]
    assert not {"id", "note"} & set(table.categories)


def test_the_llm_sees_categories_but_no_personal_values(table: db.TableInfo) -> None:
    lines = [
        line for line in format_schema([table]).splitlines() if "All values" in line
    ]
    assert lines == ["All values of order status: 'open', 'paid'"]


def test_small_tables_have_no_categories(tmp_path: Path) -> None:
    path = tmp_path / "small.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        "CREATE TABLE t (city TEXT); INSERT INTO t VALUES ('Pune'), ('Delhi');"
    )
    connection.close()
    engine = db.get_readonly_engine(path)
    assert db.get_table_info(engine, "t").categories == {}
    engine.dispose()
