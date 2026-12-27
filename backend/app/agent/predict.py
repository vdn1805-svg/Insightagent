"""Connects the ML code to the agent: rows in, forecast or unusual rows out.

No LLM is used here. The numbers and the summaries come from code.
"""

import math
from typing import TYPE_CHECKING

import pandas as pd

from app.db import QueryResult
from app.ml.anomalies import AnomalyResult
from app.ml.timeseries import BadRowsError, Frequency, TimeSeries, prepare_series

if TYPE_CHECKING:
    from app.ml.forecast import Forecast

# ML needs the full history, not only the 500 rows we show in a table.
MAX_ML_ROWS = 100_000

# Forecasts further ahead than this are mostly guessing.
MAX_PERIODS: dict[Frequency, int] = {"day": 90, "week": 26, "month": 12}
DAYS: dict[Frequency, int] = {"day": 1, "week": 7, "month": 30}


def read_series(data: QueryResult, frequency: Frequency) -> TimeSeries:
    """Turn the query result into a time series.

    A BadRowsError means that a better query could solve the problem.
    """
    if len(data.columns) != 2:
        raise BadRowsError(
            "The query must return exactly 2 columns, a date and a number, "
            f"but it returned {len(data.columns)}."
        )
    if data.truncated:
        raise BadRowsError(
            f"The query returned more than {MAX_ML_ROWS:,} rows. "
            "Group the rows by day and add up the values."
        )
    date, value = data.columns
    return prepare_series(
        [row[date] for row in data.rows], [row[value] for row in data.rows], frequency
    )


def choose_horizon(
    series: TimeSeries, asked: Frequency, periods: int | None
) -> tuple[int | None, list[str]]:
    """Return how many periods to forecast, and a note if that was changed."""
    if periods is None:
        return None, []
    if series.frequency != asked:
        # For example, 60 days were asked for, but the data is monthly.
        periods = math.ceil(periods * DAYS[asked] / DAYS[series.frequency])
    periods = max(periods, 1)
    limit = MAX_PERIODS[series.frequency]
    if periods <= limit:
        return periods, []
    return limit, [f"Forecasts are limited to {limit} {series.frequency}s ahead."]


def forecast_rows(forecast: "Forecast", frequency: Frequency) -> QueryResult:
    """Return the forecast as table rows. The chart draws the last column."""
    style = "%Y-%m" if frequency == "month" else "%Y-%m-%d"
    rows = [
        {
            frequency: start.strftime(style),
            "likely_low": round(float(row.low), 2),
            "likely_high": round(float(row.high), 2),
            "predicted": round(float(row.predicted), 2),
        }
        for start, row in forecast.values.iterrows()
    ]
    return QueryResult(list(rows[0]), rows, truncated=False)


def describe_forecast(forecast: "Forecast", frequency: Frequency, measure: str) -> str:
    """Summarize a forecast in two sentences."""
    values = forecast.values
    predicted = values["predicted"]
    name = measure.replace("_", " ")
    first, last = (_period_name(date, frequency) for date in values.index[[0, -1]])
    if len(values) == 1:
        text = (
            f"The forecast of {name} for {first} is {predicted.iloc[0]:,.0f}, likely "
            f"between {values['low'].iloc[0]:,.0f} and {values['high'].iloc[0]:,.0f}."
        )
    else:
        text = (
            f"The forecast of {name} for {len(values)} {frequency}s, from {first} to "
            f"{last}, is {predicted.mean():,.0f} per {frequency} on average."
        )
    error = forecast.scores[forecast.model].error_percent
    return (
        f"{text} It uses the {forecast.model} model, "
        f"which was off by {error:.1f}% on average in tests."
    )


def anomaly_rows(found: AnomalyResult) -> QueryResult:
    """Return the unusual rows with the reason added to each."""
    rows = [{**item.row, "why_unusual": item.reason} for item in found.anomalies]
    return QueryResult(list(rows[0]) if rows else [], rows, truncated=False)


def describe_anomalies(found: AnomalyResult) -> str:
    """Summarize the unusual rows in one or two sentences."""
    compared = ", ".join(name.replace("_", " ") for name in found.columns)
    checked = f"{found.rows_checked:,} rows checked by {compared}"
    if not found.total:
        return f"Nothing unusual was found in {checked}."
    noun = "row" if found.total == 1 else "rows"
    text = f"Found {found.total} unusual {noun} in {checked}."
    if found.total > len(found.anomalies):
        text += f" The {len(found.anomalies)} strangest are shown."
    return text


def _period_name(start: pd.Timestamp, frequency: Frequency) -> str:
    if frequency == "month":
        return f"{start:%B %Y}"
    day = f"{start.day} {start:%B %Y}"
    return f"the week of {day}" if frequency == "week" else day
