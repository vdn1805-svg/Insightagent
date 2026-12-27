"""Finds unusual rows with Isolation Forest.

The forest cuts the data at random, again and again. A normal row sits in a
crowd and needs many cuts to be alone. An unusual row is alone after a few cuts.
"""

import re
from dataclasses import dataclass
from typing import Any

import pandas as pd
from pandas.api import types

from app.ml.timeseries import SAMPLE_PATH

MIN_ROWS = 50
MAX_SHOWN = 20

# Scores go from 0 (normal) to 1 (unusual). In tests on ordinary random data,
# almost no rows passed 0.7, while clear outliers scored about 0.8.
CUTOFF = 0.7

# Scikit-learn lets each tree see only 256 rows by default. A few unusual rows
# among thousands would then be missed, so the trees see up to this many.
MAX_ROWS_PER_TREE = 10_000

# Matches "id", "Order ID", "order_no" and "InvoiceId", but not "paid".
ID_NAME = re.compile(r"(?i:(^|[_\s])(id|no|number|code)$)|[a-z]Id$")


class AnomalyError(Exception):
    """The rows cannot be checked. The message explains why."""


@dataclass
class Anomaly:
    """One unusual row."""

    row: dict[str, Any]
    score: float
    reason: str


@dataclass
class AnomalyResult:
    """The unusual rows, the strangest first."""

    anomalies: list[Anomaly]
    total: int  # how many were found, even if not all are shown
    rows_checked: int
    columns: list[str]  # the columns that were compared


def find_anomalies(rows: list[dict[str, Any]]) -> AnomalyResult:
    """Return the rows whose numbers do not fit with the others."""
    if len(rows) < MIN_ROWS:
        raise AnomalyError(
            f"Finding unusual rows needs at least {MIN_ROWS} rows, "
            f"but there are only {len(rows)}."
        )
    data = pd.DataFrame(rows)
    numbers = _number_columns(data)

    # Loaded here because it is slow and only needed for this question type.
    from sklearn.ensemble import IsolationForest

    forest = IsolationForest(
        n_estimators=200,
        max_samples=min(len(numbers), MAX_ROWS_PER_TREE),
        random_state=0,
    )
    # An empty value should not look strange, so use the middle value instead.
    filled = numbers.fillna(numbers.median())
    scores = pd.Series(-forest.fit(filled).score_samples(filled), index=filled.index)

    unusual = scores[scores > CUTOFF].sort_values(ascending=False)
    low, high = numbers.quantile(0.01), numbers.quantile(0.99)
    return AnomalyResult(
        anomalies=[
            Anomaly(rows[i], round(float(score), 2), _reason(numbers.loc[i], low, high))
            for i, score in unusual.head(MAX_SHOWN).items()
        ],
        total=len(unusual),
        rows_checked=len(rows),
        columns=list(numbers.columns),
    )


def _number_columns(data: pd.DataFrame) -> pd.DataFrame:
    """Keep the columns with real quantities, not ids or fixed values."""
    useful = [
        name
        for name in data.columns
        if types.is_numeric_dtype(data[name])
        and not types.is_bool_dtype(data[name])
        and data[name].nunique() > 1
        and not _is_id(data[name])
    ]
    if not useful:
        raise AnomalyError("There are no number columns to compare.")
    return data[useful].astype(float)


def _is_id(column: pd.Series) -> bool:
    """Recognize ids by their name, or because they simply count up."""
    if ID_NAME.search(str(column.name)):
        return True
    steps = column.sort_values().diff().dropna()
    return bool((steps == 1).all())


def _reason(row: pd.Series, low: pd.Series, high: pd.Series) -> str:
    """Say which values are outside the range that 98% of the rows are in."""
    parts = [
        f"{_pretty(name)} is {_number(value)} "
        f"(usually {_number(low[name])} to {_number(high[name])})"
        for name, value in row.items()
        if value < low[name] or value > high[name]
    ]
    if parts:
        return " and ".join(parts)
    if len(row) == 1:
        # The value lies in a gap: inside the usual range, but not near other rows.
        name, value = row.index[0], row.iloc[0]
        return f"{_pretty(name)} is {_number(value)}, and few rows have a similar value"
    values = ", ".join(f"{_pretty(name)} {_number(v)}" for name, v in row.items())
    return f"Each value is normal, but not together: {values}"


def _pretty(name: Any) -> str:
    return str(name).replace("_", " ").lower()


def _number(value: float) -> str:
    """1234.50 becomes 1,234.5 and 80.00 becomes 80."""
    text = f"{value:,.2f}"
    return text.rstrip("0").rstrip(".")


if __name__ == "__main__":
    orders = pd.read_csv(SAMPLE_PATH).to_dict("records")
    result = find_anomalies(orders)
    print(f"Checked {result.rows_checked} orders by {', '.join(result.columns)}.")
    print(f"Found {result.total} unusual ones:\n")
    for item in result.anomalies:
        order = item.row
        print(f"{order['Order ID']}  {order['Order Date']}  {order['Product']}")
        print(f"   score {item.score}: {item.reason}")
