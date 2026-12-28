"""Database helpers: open the database, read its schema and run queries."""

import math
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import CursorResult, Engine, create_engine, inspect
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import QueuePool

from app.config import BACKEND_DIR
from app.guard import QueryGuard, set_size_limits

DATA_DIR = BACKEND_DIR / "data"
CHINOOK_PATH = DATA_DIR / "chinook.sqlite"  # original, never changed
DATABASE_PATH = DATA_DIR / "insightagent.sqlite"  # working copy the app uses

# The sample tables. Uploads must never replace them. All others are uploads.
CHINOOK_TABLES = frozenset({
    "Album", "Artist", "Customer", "Employee", "Genre", "Invoice", "InvoiceLine",
    "MediaType", "Playlist", "PlaylistTrack", "Track",
})  # fmt: skip

SAMPLE_ROWS = 3
MAX_CATEGORIES = 10  # a text column with more different values is not listed
MAX_CATEGORY_LENGTH = 30
ROWS_PER_CATEGORY = 3  # categories repeat, but names and free text rarely do
MAX_ROWS = 500
MAX_RESULT_BYTES = 50_000_000  # all text in one result

Row = dict[str, Any]


class DatabaseError(Exception):
    """A database problem with a message that is safe to show or send to the LLM."""


class QueryBlockedError(DatabaseError):
    """The query used a table or function that is not allowed."""


@dataclass
class TableInfo:
    """What the LLM needs to know about one table."""

    name: str
    columns: dict[str, str]  # column name -> type
    foreign_keys: list[str]  # for example "CustomerId -> Customer.CustomerId"
    sample_rows: list[Row]
    row_count: int = 0
    # All values of the text columns that hold categories, such as a status
    categories: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class QueryResult:
    """Rows returned by a query."""

    columns: list[str]
    rows: list[Row]
    truncated: bool  # True if there were more rows than the limit


def ensure_database() -> Path:
    """Create the working copy from Chinook the first time the app runs."""
    if not DATABASE_PATH.exists():
        if not CHINOOK_PATH.exists():
            raise DatabaseError(
                f"Chinook not found at {CHINOOK_PATH}. See the README to download it."
            )
        shutil.copyfile(CHINOOK_PATH, DATABASE_PATH)
    return DATABASE_PATH


def get_readonly_engine(path: Path) -> Engine:
    """Open a SQLite file so that SQLite itself refuses any change to it."""
    # Connect directly: SQLAlchemy decodes the address, so a "#" in a folder name
    # would cut off "?mode=ro" and silently make the connection writable.
    uri = f"{path.resolve().as_uri()}?mode=ro"

    def connect() -> sqlite3.Connection:
        connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
        set_size_limits(connection)
        return connection

    return create_engine("sqlite://", creator=connect, poolclass=QueuePool)


def list_tables(engine: Engine) -> list[str]:
    """Return all table names."""
    return inspect(engine).get_table_names()


def get_table_info(engine: Engine, table: str) -> TableInfo:
    """Return the columns, foreign keys and sample rows of one table."""
    if table not in list_tables(engine):
        raise DatabaseError(f"Table '{table}' does not exist.")

    inspector = inspect(engine)
    columns = {col["name"]: str(col["type"]) for col in inspector.get_columns(table)}
    foreign_keys = [
        f"{column} -> {key['referred_table']}.{referred}"
        for key in inspector.get_foreign_keys(table)
        for column, referred in zip(key["constrained_columns"], key["referred_columns"])
    ]
    quoted = engine.dialect.identifier_preparer.quote_identifier(table)
    sample = run_query(engine, f"SELECT * FROM {quoted} LIMIT {SAMPLE_ROWS}")
    count = run_query(engine, f"SELECT COUNT(*) AS total FROM {quoted}")
    total = count.rows[0]["total"]
    categories = {
        name: values
        for name, kind in columns.items()
        if "CHAR" in kind.upper() or "TEXT" in kind.upper()
        if (values := _find_categories(engine, table, name, total))
    }
    return TableInfo(table, columns, foreign_keys, sample.rows, total, categories)


def _find_categories(
    engine: Engine, table: str, column: str, row_count: int
) -> list[str]:
    """Return all values of a column if they are categories, or an empty list."""
    quote = engine.dialect.identifier_preparer.quote_identifier
    name = quote(column)
    # The LIMIT lets SQLite stop early in columns with many values.
    found = run_query(
        engine,
        f"SELECT DISTINCT {name} AS value FROM {quote(table)} "
        f"WHERE {name} IS NOT NULL LIMIT {MAX_CATEGORIES + 1}",
    )
    values = [str(row["value"]) for row in found.rows]
    is_category = (
        len(values) <= MAX_CATEGORIES
        and len(values) * ROWS_PER_CATEGORY <= row_count
        and all(len(value) <= MAX_CATEGORY_LENGTH for value in values)
    )
    return sorted(values) if is_category else []


def get_schema(engine: Engine) -> list[TableInfo]:
    """Return the details of every table."""
    return [get_table_info(engine, table) for table in list_tables(engine)]


def run_query(engine: Engine, sql: str, max_rows: int = MAX_ROWS) -> QueryResult:
    """Run a query and return at most max_rows rows."""
    guard = QueryGuard()
    try:
        with (
            engine.connect() as connection,
            guard.watch(connection.connection.driver_connection),
        ):
            # exec_driver_sql sends the SQL as it is. text() would treat the
            # ":M" in a value like '%H:%M' as a missing parameter.
            result = connection.exec_driver_sql(sql)
            if not result.returns_rows:
                raise DatabaseError("The query did not return any rows or columns.")
            columns = unique_names(list(result.keys()))
            # Ask for one extra row to find out if there are more.
            records = _fetch(result, max_rows + 1)
    except SQLAlchemyError as error:
        # Otherwise keep SQLite's own short message, such as "no such column: x".
        if guard.reason and not guard.timed_out:
            raise QueryBlockedError(guard.reason) from error
        message = guard.reason or str(getattr(error, "orig", None) or error)
        raise DatabaseError(message) from error

    rows = [
        dict(zip(columns, map(_json_safe, record))) for record in records[:max_rows]
    ]
    return QueryResult(columns, rows, truncated=len(records) > max_rows)


def _fetch(result: CursorResult, count: int) -> list[Any]:
    """Read up to count rows, but stop if they need too much memory."""
    records, size = [], 0
    for record in result:
        size += sum(len(v) for v in record if isinstance(v, (str, bytes)))
        if size > MAX_RESULT_BYTES:
            raise DatabaseError(
                "The result is too large. Select fewer or shorter columns."
            )
        records.append(record)
        if len(records) == count:
            break
    return records


def _json_safe(value: Any) -> Any:
    """Replace the few SQLite values that cannot be sent as JSON."""
    if isinstance(value, bytes):
        return "[binary data]"
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def unique_names(names: list[str]) -> list[str]:
    """Rename repeated columns (Name, Name_2) so no value is lost in a dict."""
    unique: list[str] = []
    for name in names:
        candidate, number = name, 2
        while candidate in unique:
            candidate, number = f"{name}_{number}", number + 1
        unique.append(candidate)
    return unique


if __name__ == "__main__":
    db = get_readonly_engine(ensure_database())
    for info in get_schema(db):
        print(f"{info.name}: {', '.join(info.columns)}")

    print("\nSample rows from Customer:")
    for row in get_table_info(db, "Customer").sample_rows:
        print(f"  {row['FirstName']} {row['LastName']}, {row['Country']}")
