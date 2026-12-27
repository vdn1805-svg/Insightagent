"""Turns query rows into a clean time series: one total per day, week or month."""

import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pandas as pd

SAMPLE_PATH = Path(__file__).parents[2] / "samples" / "store_sales.csv"

Frequency = Literal["day", "week", "month"]

# Pandas codes, from the finest to the coarsest. Weeks start on Monday.
CODES: dict[Frequency, str] = {"day": "D", "week": "W-SUN", "month": "M"}

# A model needs to see patterns repeat, for example at least 2 full years of months.
MIN_PERIODS: dict[Frequency, int] = {"day": 60, "week": 52, "month": 24}

# Pandas codes for the first day of each period.
START_CODES: dict[Frequency, str] = {"day": "D", "week": "W-MON", "month": "MS"}

MAX_MISSING_SHARE = 0.1  # a period missing more than 10% of its days is incomplete
MAX_EMPTY_SHARE = 0.5

# A time zone after a time, such as the "+05:30" in 2024-05-31T10:00:00+05:30
TIME_ZONE = r"(:\d\d(?:\.\d+)?)\s*(?:Z|[+-]\d\d:?\d\d)$"


class TimeSeriesError(Exception):
    """The data cannot be used as a time series. The message explains why."""


class BadRowsError(TimeSeriesError):
    """The query returned the wrong kind of values. A better query may help."""


@dataclass
class TimeSeries:
    """One total per period, with no gaps."""

    values: pd.Series  # index: the first day of each period
    frequency: Frequency
    notes: list[str] = field(default_factory=list)  # what was changed, for the user


def prepare_series(
    dates: Sequence[Any], values: Sequence[Any], frequency: Frequency
) -> TimeSeries:
    """Add up the values per period, fill the gaps and drop incomplete periods."""
    data = _parse(dates, values)
    source = _source_frequency(data["date"])
    notes = []
    if list(CODES).index(source) > list(CODES).index(frequency):
        notes.append(f"The data has one value per {source}, so {source}s are used.")
        frequency = source

    periods = data["date"].dt.to_period(CODES[frequency])
    totals = data["value"].groupby(periods).sum()
    every_period = pd.period_range(totals.index.min(), totals.index.max())
    series = totals.reindex(every_period)

    series, dropped = _drop_incomplete_ends(series, data["date"], source)
    for period in dropped:
        start = period.start_time.date()
        notes.append(f"Left out the incomplete {frequency} starting {start}.")

    _check_length(series, frequency)
    empty = int(series.isna().sum())
    if empty > MAX_EMPTY_SHARE * len(series):
        raise TimeSeriesError(
            f"{empty} of {len(series)} {frequency}s have no data. "
            "Check for wrong dates, or use longer periods."
        )
    if empty:
        notes.append(f"{frequency.capitalize()}s with no data, counted as 0: {empty}.")

    # For totals, no rows means nothing was sold, so a gap really is a 0.
    series = series.fillna(0.0)
    series.index = series.index.to_timestamp()
    return TimeSeries(series, frequency, notes)


def future_dates(series: TimeSeries, periods: int) -> pd.DatetimeIndex:
    """Return the first day of each of the next periods."""
    last = series.values.index[-1]
    code = START_CODES[series.frequency]
    return pd.date_range(last, periods=periods + 1, freq=code)[1:]


def load_sample(frequency: Frequency) -> TimeSeries:
    """Prepare the sample sales file, for demos and tests."""
    orders = pd.read_csv(SAMPLE_PATH)
    return prepare_series(orders["Order Date"], orders["Amount"], frequency)


def _parse(dates: Sequence[Any], values: Sequence[Any]) -> pd.DataFrame:
    """Read the dates and numbers, and ignore rows where either is empty."""
    data = pd.DataFrame({"date": list(dates), "value": list(values)}).dropna()
    if data.empty:
        raise TimeSeriesError("There are no rows with both a date and a value.")

    text = data["date"].astype(str)
    # Keep the local date. Converting to UTC could move an order to another day.
    local = text.str.replace(TIME_ZONE, r"\1", regex=True)
    parsed = pd.to_datetime(local, format="ISO8601", errors="coerce")
    if parsed.isna().any():
        example = text[parsed.isna()].iloc[0]
        raise BadRowsError(f"'{example}' is not a date like 2024-05-31.")
    try:
        numbers = pd.to_numeric(data["value"]).astype(float)
    except (TypeError, ValueError) as error:
        raise BadRowsError("The values to predict must be numbers.") from error
    return pd.DataFrame({"date": parsed, "value": numbers})


def _source_frequency(dates: pd.Series) -> Frequency:
    """Find out if the rows are already weekly or monthly totals."""
    days = dates.dt.normalize().drop_duplicates()
    if len(days) < 2:
        return "day"
    if (days.dt.day == 1).all():
        if (days.dt.month == 1).all():
            raise TimeSeriesError("Yearly totals are too few to learn from. Use months.")
        return "month"
    return "week" if days.dt.day_of_week.nunique() == 1 else "day"


def _drop_incomplete_ends(
    series: pd.Series, dates: pd.Series, source: Frequency
) -> tuple[pd.Series, list[pd.Period]]:
    """Remove the first and last period if the data covers only part of them.

    Without this, a month with 5 days of sales would look like a crash.
    """
    # A monthly total dated 2024-05-01 covers all of May, not only one day.
    first_day = dates.min().to_period(CODES[source]).start_time
    last_day = dates.max().to_period(CODES[source]).end_time

    first, last = series.index[0], series.index[-1]
    dropped = []
    if _missing_share(first, first_day - first.start_time) > MAX_MISSING_SHARE:
        dropped.append(first)
    if last != first or not dropped:
        if _missing_share(last, last.end_time - last_day) > MAX_MISSING_SHARE:
            dropped.append(last)
    return series.drop(dropped), dropped


def _missing_share(period: pd.Period, missing: pd.Timedelta) -> float:
    """Return how much of a period is missing, from 0 to 1."""
    return missing / (period.end_time - period.start_time)


def _check_length(series: pd.Series, frequency: Frequency) -> None:
    """Stop if there is too little history to learn from."""
    needed = MIN_PERIODS[frequency]
    if len(series) < needed:
        raise TimeSeriesError(
            f"A forecast needs at least {needed} full {frequency}s of data, "
            f"but there are only {len(series)}."
        )


if __name__ == "__main__":
    chosen = sys.argv[1] if len(sys.argv) > 1 else "month"
    if chosen not in CODES:
        sys.exit("Usage: python -m app.ml.timeseries [day|week|month]")
    result = load_sample(chosen)
    print(f"The orders became {len(result.values)} {result.frequency}s.")
    for note in result.notes:
        print(f"Note: {note}")
    print("\nThe last 6:")
    for start, total in result.values.tail(6).items():
        print(f"  {start.date()}  {total:>10,.0f}")
