"""Tests for the table index."""

import sqlite3
from pathlib import Path

import pytest
from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
from sqlalchemy import Engine

from app.agent.table_search import (
    TableIndex,
    add_linked_tables,
    describe,
    index_folder,
)
from app.db import TableInfo, get_readonly_engine, get_schema
from app.upload import load_csv
from samples.make_big_company import make_database

MODEL_FILE = ONNXMiniLM_L6_V2.DOWNLOAD_PATH / "onnx" / "model.onnx"
needs_model = pytest.mark.skipif(
    not MODEL_FILE.exists(), reason="search model not downloaded"
)
TOPICS = ["sales", "staff", "music"]


class FakeEmbed:
    """Counts topic words instead of using the real model, and remembers its work."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def __call__(self, texts: list[str]) -> list[list[float]]:
        self.texts += texts
        return [[text.count(topic) + 0.1 for topic in TOPICS] for text in texts]


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        "CREATE TABLE sales (id INTEGER, amount REAL);"
        "CREATE TABLE staff (id INTEGER, email TEXT);"
        "INSERT INTO staff VALUES (1, 'asha@example.com');"
    )
    connection.close()
    return path


@pytest.fixture
def engine(database: Path) -> Engine:
    return get_readonly_engine(database)


def test_describes_a_table_in_words() -> None:
    table = TableInfo(
        name="InvoiceLine",
        columns={"InvoiceLineId": "INTEGER", "UnitPrice": "REAL", "paid": "INTEGER"},
        foreign_keys=["InvoiceId -> Invoice.InvoiceId"],
        sample_rows=[{"InvoiceLineId": 1, "UnitPrice": 0.99, "paid": 1}],
    )
    assert describe(table) == "invoice line: unit price, paid"


def test_finds_the_best_table_first(database: Path, engine: Engine) -> None:
    index = TableIndex(index_folder(database), FakeEmbed())
    assert index.search("sales") == []  # nothing is in the index yet
    index.update(get_schema(engine))
    found = index.search("sales", count=10)
    assert [name for name, _ in found] == ["sales", "staff"]
    assert found[0][1] > found[1][1]


def test_only_embeds_what_has_changed(database: Path, engine: Engine) -> None:
    embed = FakeEmbed()
    index = TableIndex(index_folder(database), embed)
    assert sorted(index.update(get_schema(engine))) == ["sales", "staff"]
    assert index.update(get_schema(engine)) == []
    assert len(embed.texts) == 2

    load_csv(database, "music.csv", b"song,artist\nA,B\n")  # a new table
    assert index.update(get_schema(engine)) == ["music"]
    load_csv(database, "music.csv", b"song,year\nA,2001\n")  # with other columns
    assert index.update(get_schema(engine)) == ["music"]
    assert embed.texts[2:] == ["music: song, artist", "music: song, year"]
    assert index.search("music")[0][0] == "music"


def test_forgets_deleted_tables(database: Path, engine: Engine) -> None:
    index = TableIndex(index_folder(database), FakeEmbed())
    index.update(get_schema(engine))
    connection = sqlite3.connect(database)
    connection.execute("DROP TABLE staff")
    connection.close()
    assert index.update(get_schema(engine)) == ["staff"]
    assert [name for name, _ in index.search("staff")] == ["sales"]


def test_is_saved_on_disk(database: Path, engine: Engine) -> None:
    TableIndex(index_folder(database), FakeEmbed()).update(get_schema(engine))
    reopened = TableIndex(index_folder(database), FakeEmbed())
    assert reopened.update(get_schema(engine)) == []
    assert reopened.search("sales")[0][0] == "sales"


def test_holds_no_values_from_the_rows(database: Path, engine: Engine) -> None:
    embed = FakeEmbed()
    TableIndex(index_folder(database), embed).update(get_schema(engine))
    assert "asha" not in " ".join(embed.texts)


def make_table(name: str, *targets: str) -> TableInfo:
    links = [f"{target}_id -> {target}.id" for target in targets]
    return TableInfo(name, {"id": "INTEGER"}, links, sample_rows=[])


def test_adds_the_tables_a_join_needs() -> None:
    tables = [
        make_table("returns", "lines"),
        make_table("lines", "products"),
        make_table("products", "brands"),
        make_table("brands"),
        make_table("staff", "staff"),  # each person's manager is also in staff
        make_table("rooms"),
    ]
    # Two steps along the links: brands is three steps away.
    assert add_linked_tables(["returns"], tables) == ["returns", "lines", "products"]
    assert add_linked_tables(["staff", "rooms"], tables) == ["staff", "rooms"]
    # The index can still know a table that was deleted a moment ago.
    assert add_linked_tables(["deleted", "rooms"], tables) == ["rooms"]


@needs_model
def test_customer_spending_finds_the_invoice_tables(tmp_path: Path) -> None:
    path = tmp_path / "big.sqlite"
    make_database(path)
    index = TableIndex(index_folder(path))
    index.update(get_schema(get_readonly_engine(path)))
    found = [name for name, _ in index.search("customer spending")]
    assert {"customer_invoices", "customer_payments"} <= set(found)
