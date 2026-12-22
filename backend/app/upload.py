"""Loads an uploaded CSV file into a table of the working database."""

import io
import math
import re
import sys
import warnings
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from pandas.errors import EmptyDataError, ParserError, ParserWarning
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

from app import db

MAX_CSV_BYTES = 20 * 1024 * 1024  # 20 MB


class UploadError(Exception):
    """The file cannot be loaded. The message explains why."""


@dataclass
class UploadResult:
    """What was created from the CSV file."""

    table: str
    row_count: int
    columns: list[str]
    replaced: bool  # True if an earlier upload with this name was replaced


def load_csv(
    database: Path, filename: str, content: bytes, protected: Collection[str] = ()
) -> UploadResult:
    """Load a CSV file into its own table. Protected tables are never replaced."""
    if Path(filename).suffix.lower() != ".csv":
        raise UploadError("Please upload a .csv file.")
    if len(content) > MAX_CSV_BYTES:
        raise UploadError(f"The file is over {MAX_CSV_BYTES // 1024 ** 2} MB.")

    table = clean_name(Path(filename).stem, fallback="upload")
    # SQLite ignores upper and lower case in table names, so compare in lowercase.
    if table in {name.lower() for name in protected}:
        raise UploadError(
            f"'{table}' is already a built-in table. Rename the file and try again."
        )

    data = _read_csv(content)
    data.columns = clean_columns(list(data.columns))
    replaced = _save(database, table, data)
    return UploadResult(table, len(data), list(data.columns), replaced)


def clean_name(name: str, fallback: str) -> str:
    """Turn 'Unit Price ($)' into 'unit_price'."""
    cleaned = re.sub(r"\W+", "_", str(name).strip().lower()).strip("_")
    cleaned = re.sub(r"_+", "_", cleaned) or fallback
    # Names that start with a digit or "sqlite_" cause trouble in SQL.
    if cleaned[0].isdigit() or cleaned.startswith("sqlite_"):
        cleaned = f"t_{cleaned}"
    return cleaned


def clean_columns(names: list[str]) -> list[str]:
    """Clean all column names and number the ones that end up the same."""
    cleaned = [clean_name(n, f"column_{i}") for i, n in enumerate(names, start=1)]
    return db.unique_names(cleaned)


def _read_csv(content: bytes) -> pd.DataFrame:
    """Parse the file, trying the two most common text encodings."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")  # older Excel files

    try:
        with warnings.catch_warnings():
            # Pandas only warns when it drops extra values. Treat that as an error.
            warnings.simplefilter("error", ParserWarning)
            data = pd.read_csv(
                io.StringIO(text),
                sep=_find_separator(text),
                index_col=False,
                low_memory=False,
            )
    except EmptyDataError as error:
        raise UploadError("The file is empty.") from error
    except (ParserError, ParserWarning) as error:
        raise UploadError(
            "The file is not a valid CSV: some rows do not match the header."
        ) from error
    if data.empty:
        raise UploadError("The file has column names but no rows.")
    return _fix_types(data)


def _find_separator(text: str) -> str:
    """Pick the separator used most in the header: comma, semicolon or tab."""
    header = text.lstrip().partition("\n")[0]
    return max(",;\t", key=header.count)


def _fix_types(data: pd.DataFrame) -> pd.DataFrame:
    """Make every column safe to store in SQLite."""
    data = data.replace([math.inf, -math.inf], None)
    # Keeps whole numbers whole (5, not 5.0) in columns with missing values.
    data = data.convert_dtypes()
    for name in data.columns:
        # Numbers too big for SQLite, such as long ids, are kept as text.
        if data[name].dtype == object or data[name].dtype == "UInt64":
            data[name] = data[name].astype("string")
    return data


def _save(database: Path, table: str, data: pd.DataFrame) -> bool:
    """Write the table and return True if it replaced an earlier one."""
    # This is the only writable connection in the app. The agent never gets it.
    engine = create_engine(URL.create("sqlite", database=str(database)))
    try:
        with engine.begin() as connection:
            # One transaction: other requests see the old table or the new one,
            # never a missing table. If saving fails, the old table stays.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            replaced = inspect(connection).has_table(table)
            data.to_sql(table, connection, if_exists="replace", index=False)
        return replaced
    except SQLAlchemyError as error:
        raise UploadError("The file could not be saved to the database.") from error
    finally:
        engine.dispose()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.upload path/to/file.csv")
    csv_path = Path(sys.argv[1])
    try:
        outcome = load_csv(
            db.ensure_database(),
            csv_path.name,
            csv_path.read_bytes(),
            protected=db.CHINOOK_TABLES,
        )
    except (OSError, UploadError, db.DatabaseError) as problem:
        sys.exit(f"{type(problem).__name__}: {problem}")
    print(f"Table:   {outcome.table}{' (replaced)' if outcome.replaced else ''}")
    print(f"Rows:    {outcome.row_count}")
    print(f"Columns: {', '.join(outcome.columns)}")
