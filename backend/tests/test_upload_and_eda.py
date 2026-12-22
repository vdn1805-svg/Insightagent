"""Tests for CSV upload and the EDA summary."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from app.db import DatabaseError, get_readonly_engine, list_tables, run_query
from app.eda import summarize_table
from app.upload import UploadError, UploadResult, clean_columns, load_csv

SALES = b"""Order Date,City,Unit Price ($),Qty
2024-01-05,Pune,100.5,2
2024-01-06,Delhi,,3
2024-01-07,Pune,50,
2024-01-07,Pune,50,
"""


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "test.sqlite"


def upload(database: Path, content: bytes, name: str = "My Sales.csv") -> UploadResult:
    return load_csv(database, name, content, protected=["Customer"])


def test_loads_a_csv_with_clean_names(database: Path) -> None:
    result = upload(database, SALES)
    assert result.table == "my_sales"
    assert result.row_count == 4
    assert result.columns == ["order_date", "city", "unit_price", "qty"]
    assert result.replaced is False

    rows = run_query(get_readonly_engine(database), "SELECT * FROM my_sales").rows
    assert rows[0]["qty"] == 2 and isinstance(rows[0]["qty"], int)
    assert rows[1]["unit_price"] is None


def test_cleans_difficult_column_names() -> None:
    names = ["Total Sales", "total-sales", "2024", "%", "  Name  ", "a__b"]
    assert clean_columns(names) == [
        "total_sales", "total_sales_2", "t_2024", "column_4", "name", "a_b",
    ]  # fmt: skip


def test_uploading_again_replaces_the_table(database: Path) -> None:
    upload(database, SALES)
    result = upload(database, b"a\n1\n")
    assert result.replaced is True
    engine = get_readonly_engine(database)
    assert list_tables(engine) == ["my_sales"]
    assert run_query(engine, "SELECT * FROM my_sales").rows == [{"a": 1}]


def test_never_replaces_a_builtin_table(database: Path) -> None:
    with pytest.raises(UploadError, match="built-in table"):
        upload(database, SALES, name="CUSTOMER.csv")


def test_reads_older_excel_encoding(database: Path) -> None:
    upload(database, "name\nJosé\n".encode("cp1252"), name="people.csv")
    rows = run_query(get_readonly_engine(database), "SELECT name FROM people").rows
    assert rows == [{"name": "José"}]


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("notes.txt", b"a\n1\n", "upload a .csv file"),
        ("x.csv", b"", "is empty"),
        ("x.csv", b"a,b\n", "no rows"),
        ("x.csv", b"a,b\n1,2,3\n", "do not match the header"),
        ("x.csv", b"a,b\n1,2\n1,2,3\n", "do not match the header"),
    ],
)
def test_explains_bad_files(
    database: Path, name: str, content: bytes, message: str
) -> None:
    with pytest.raises(UploadError, match=message):
        upload(database, content, name=name)


def test_eda_summary(database: Path) -> None:
    upload(database, SALES)
    summary = summarize_table(get_readonly_engine(database), "my_sales")
    assert summary.row_count == 4
    assert summary.duplicate_rows == 1

    date, city, price, qty = summary.columns
    assert date.type == "date"
    assert date.stats == {"earliest": "2024-01-05", "latest": "2024-01-07"}
    assert city.type == "text"
    assert city.stats == {"most_common": "Pune", "count": 3}
    assert price.type == "number"
    assert (price.missing, price.missing_percent) == (1, 25.0)
    assert (price.stats["min"], price.stats["max"]) == (50.0, 100.5)
    assert price.stats["median"] == 50.0
    assert qty.missing == 2


def test_eda_can_always_be_sent_as_json(database: Path) -> None:
    # A single row and an empty column are where NaN usually appears.
    upload(database, b"a,b\n1,\n")
    summary = summarize_table(get_readonly_engine(database), "my_sales")
    json.dumps(asdict(summary), allow_nan=False)
    assert summary.columns[1].type == "empty"


def test_eda_for_a_missing_table(database: Path) -> None:
    upload(database, SALES)
    with pytest.raises(DatabaseError, match="'nope' does not exist"):
        summarize_table(get_readonly_engine(database), "nope")


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"a;b\n1;2\n", {"a": 1, "b": 2}),  # semicolons, as in European Excel
        (b"a\tb\n1\t2\n", {"a": 1, "b": 2}),
        (b"a,b\ninf,2\n5,3\n", {"a": None, "b": 2}),
        (b"a\n18446744073709551615\n", {"a": "18446744073709551615"}),
        (b"a\n99999999999999999999999\n1\n", {"a": "99999999999999999999999"}),
    ],
)
def test_handles_unusual_values(
    database: Path, content: bytes, expected: dict[str, object]
) -> None:
    upload(database, content)
    engine = get_readonly_engine(database)
    assert run_query(engine, "SELECT * FROM my_sales").rows[0] == expected
    summary = summarize_table(engine, "my_sales")
    json.dumps(asdict(summary), allow_nan=False)


def test_a_failed_upload_keeps_the_old_table(database: Path) -> None:
    upload(database, SALES)
    # SQLite allows at most 2000 columns, so saving this file fails.
    too_wide = ",".join(f"c{i}" for i in range(2500)) + "\n" + ",".join("1" * 2500)
    with pytest.raises(UploadError, match="could not be saved"):
        upload(database, too_wide.encode())
    engine = get_readonly_engine(database)
    assert len(run_query(engine, "SELECT * FROM my_sales").rows) == 4
