"""EDA (exploratory data analysis): a quick summary of any table."""

import sys
from dataclasses import dataclass
from typing import Any, Literal

import pandas as pd
from pandas.api import types
from sqlalchemy import Engine

from app import db

ColumnType = Literal["number", "date", "text", "empty"]


@dataclass
class ColumnSummary:
    """The main facts about one column."""

    name: str
    type: ColumnType
    missing: int
    missing_percent: float
    unique: int
    stats: dict[str, Any]


@dataclass
class TableSummary:
    """The main facts about one table."""

    table: str
    row_count: int
    duplicate_rows: int
    columns: list[ColumnSummary]


def summarize_table(engine: Engine, table: str) -> TableSummary:
    """Read a table with Pandas and describe every column."""
    if table not in db.list_tables(engine):
        raise db.DatabaseError(f"Table '{table}' does not exist.")
    quoted = engine.dialect.identifier_preparer.quote_identifier(table)
    with engine.connect() as connection:
        data = pd.read_sql_query(f"SELECT * FROM {quoted}", connection)

    return TableSummary(
        table=table,
        row_count=len(data),
        duplicate_rows=int(data.duplicated().sum()),
        columns=[_summarize_column(data[name]) for name in data.columns],
    )


def _summarize_column(column: pd.Series) -> ColumnSummary:
    """Describe one column."""
    missing = int(column.isna().sum())
    values = column.dropna()
    kind = _column_type(values)
    return ColumnSummary(
        name=str(column.name),
        type=kind,
        missing=missing,
        missing_percent=round(100 * missing / len(column), 1) if len(column) else 0.0,
        unique=int(values.nunique()),
        stats=_stats(values, kind),
    )


def _column_type(values: pd.Series) -> ColumnType:
    """Decide if the values are numbers, dates or text."""
    if values.empty:
        return "empty"
    if types.is_numeric_dtype(values):
        return "number"
    # SQLite stores dates as text, so look for values like 2024-05-31.
    text = values.astype(str)
    if text.str.match(r"\d{4}-\d{2}-\d{2}").all():
        if pd.to_datetime(text, format="ISO8601", errors="coerce").notna().all():
            return "date"
    return "text"


def _stats(values: pd.Series, kind: ColumnType) -> dict[str, Any]:
    """Return the statistics that make sense for this type of column."""
    if kind == "number":
        return {
            "min": _round(values.min()),
            "max": _round(values.max()),
            "mean": _round(values.mean()),
            "median": _round(values.median()),
            # The spread of a single value is undefined, so report 0.
            "std": _round(values.std()) if len(values) > 1 else 0.0,
        }
    if kind == "date":
        return {"earliest": str(values.min()), "latest": str(values.max())}
    if kind == "text":
        counts = values.astype(str).value_counts()
        return {"most_common": counts.index[0], "count": int(counts.iloc[0])}
    return {}


def _round(value: Any) -> float:
    """Convert a Pandas number to a normal Python number with 2 decimals."""
    return round(float(value), 2)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.eda table_name")
    try:
        summary = summarize_table(
            db.get_readonly_engine(db.ensure_database()), sys.argv[1]
        )
    except db.DatabaseError as error:
        sys.exit(f"DatabaseError: {error}")
    print(f"{summary.table}: {summary.row_count} rows, "
          f"{summary.duplicate_rows} duplicate rows\n")
    for item in summary.columns:
        details = ", ".join(f"{key}={value}" for key, value in item.stats.items())
        print(f"{item.name} ({item.type}): {item.missing} missing "
              f"({item.missing_percent}%), {item.unique} unique. {details}")
