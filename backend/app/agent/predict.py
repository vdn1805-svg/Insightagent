"""Connects the ML code to the agent: rows in, forecast or unusual rows out.

No LLM is used here. The numbers and the summaries come from code.
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd

from app.db import QueryResult
from app.ml.anomalies import AnomalyResult
from app.ml.text import short_number
from app.ml.timeseries import BadRowsError, Frequency, TimeSeries, prepare_series

if TYPE_CHECKING:
    from app.ml.forecast import Forecast

# ML needs the full history, not only the 500 rows we show in a table.
MAX_ML_ROWS = 100_000

# Forecasts further ahead than this are mostly guessing.
MAX_PERIODS: dict[Frequency, int] = {"day": 90, "week": 26, "month": 12}
DAYS: dict[Frequency, int] = {"day": 1, "week": 7, "month": 30}

# How much of the past to show before the forecast in the chart.
HISTORY_SHOWN: dict[Frequency, int] = {"day": 90, "week": 52, "month": 36}


@dataclass
class HistoryPoint:
    """The real total of one past period."""

    period: str
    value: float


@dataclass
class ModelScore:
    """How well one model did in the tests on past data."""

    model: str
    mae: float
    error_percent: float
    chosen: bool


@dataclass
class ForecastDetails:
    """What the web page needs to draw and explain a forecast."""

    measure: str
    frequency: Frequency
    history: list[HistoryPoint]
    scores: list[ModelScore]  # the best first
    reasons: list[str]  # empty unless XGBoost made the forecast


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
    rows = [
        {
            frequency: _period_code(start, frequency),
            "likely_low": round(float(row.low), 2),
            "likely_high": round(float(row.high), 2),
            "predicted": round(float(row.predicted), 2),
        }
        for start, row in forecast.values.iterrows()
    ]
    return QueryResult(list(rows[0]), rows, truncated=False)


def forecast_details(
    forecast: "Forecast", series: TimeSeries, measure: str
) -> ForecastDetails:
    """Collect the recent past, the model scores and the reasons."""
    recent = series.values.tail(HISTORY_SHOWN[series.frequency])
    scores = [
        ModelScore(name, score.mae, score.error_percent, name == forecast.model)
        for name, score in forecast.scores.items()
    ]
    why = forecast.explanation
    return ForecastDetails(
        measure=measure,
        frequency=series.frequency,
        history=[
            HistoryPoint(_period_code(start, series.frequency), round(float(value), 2))
            for start, value in recent.items()
        ],
        scores=sorted(scores, key=lambda score: score.mae),
        reasons=[why.trend_text, *(r.text for r in why.reasons)] if why else [],
    )


def describe_forecast(forecast: "Forecast", frequency: Frequency, measure: str) -> str:
    """Summarize a forecast in two sentences."""
    values = forecast.values
    predicted = values["predicted"]
    name = measure.replace("_", " ")
    first, last = (_period_name(date, frequency) for date in values.index[[0, -1]])
    if len(values) == 1:
        only, low, high = (
            short_number(values[column].iloc[0])
            for column in ("predicted", "low", "high")
        )
        text = (
            f"The forecast of {name} for {first} is {only}, "
            f"likely between {low} and {high}."
        )
    else:
        text = (
            f"The forecast of {name} for {len(values)} {frequency}s, from {first} to "
            f"{last}, is {short_number(predicted.mean())} per {frequency} on average."
        )
    error = forecast.scores[forecast.model].error_percent
    return (
        f"{text} It uses the {forecast.model} model, "
        f"which was off by {error:.1f}% on average in tests."
    )


def anomaly_rows(found: AnomalyResult) -> QueryResult:
    """Return the unusual rows with the reason in front, where it is easy to see."""
    rows = [{"why_unusual": item.reason, **item.row} for item in found.anomalies]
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


def _period_code(start: pd.Timestamp, frequency: Frequency) -> str:
    """Return 2026-12 for a month, and 2026-12-01 for a day or a week."""
    return start.strftime("%Y-%m" if frequency == "month" else "%Y-%m-%d")


def _period_name(start: pd.Timestamp, frequency: Frequency) -> str:
    if frequency == "month":
        return f"{start:%B %Y}"
    day = f"{start.day} {start:%B %Y}"
    return f"the week of {day}" if frequency == "week" else day
