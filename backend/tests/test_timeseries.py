"""Tests for preparing time series."""

import pandas as pd
import pytest

from app.ml.timeseries import TimeSeriesError, prepare_series


def days(start: str, end: str) -> list[str]:
    """Return every day between two dates as text, like SQLite does."""
    return [str(day.date()) for day in pd.date_range(start, end)]


def test_adds_up_all_rows_of_a_day() -> None:
    dates = days("2024-01-01", "2024-03-31") * 2  # two orders each day
    result = prepare_series(dates, [10] * len(dates), "day")
    assert len(result.values) == 91
    assert (result.values == 20).all()
    assert result.notes == []


def test_a_day_without_sales_becomes_zero() -> None:
    dates = days("2024-01-01", "2024-03-31")
    dates.remove("2024-02-10")
    result = prepare_series(dates, [10] * len(dates), "day")
    assert len(result.values) == 91
    assert result.values["2024-02-10"] == 0
    assert result.notes == ["Periods with no data, counted as 0: 1."]


def test_groups_days_into_months_and_weeks() -> None:
    dates = days("2023-01-01", "2024-12-31")
    months = prepare_series(dates, [1] * len(dates), "month").values
    assert len(months) == 24
    assert months["2024-02-01"] == 29  # 2024 is a leap year

    weeks = prepare_series(dates, [1] * len(dates), "week").values
    assert (weeks == 7).all()
    assert set(weeks.index.day_name()) == {"Monday"}


def test_leaves_out_incomplete_months_at_both_ends() -> None:
    dates = days("2022-01-20", "2024-06-05")
    result = prepare_series(dates, [1] * len(dates), "month")
    assert str(result.values.index[0].date()) == "2022-02-01"
    assert str(result.values.index[-1].date()) == "2024-05-01"
    assert result.notes == [
        "Left out the incomplete month starting 2022-01-01.",
        "Left out the incomplete month starting 2024-06-01.",
    ]


def test_keeps_a_month_that_only_misses_its_last_day() -> None:
    # The shop may simply have been closed on that day.
    dates = days("2022-01-01", "2024-06-29")
    result = prepare_series(dates, [1] * len(dates), "month")
    assert str(result.values.index[-1].date()) == "2024-06-01"


def test_monthly_totals_are_complete_and_not_split_into_days() -> None:
    dates = [str(m)[:7] for m in pd.period_range("2022-01", "2024-06", freq="M")]
    result = prepare_series(dates, range(30), "day")
    assert result.frequency == "month"
    assert result.values.tolist() == list(range(30))
    assert result.notes == ["The data has one value per month, so months are used."]


@pytest.mark.parametrize(
    "time", [" 18:30:00", "T02:00:00+05:30", "T23:00-0800", "T10:00:00.123Z"]
)
def test_times_and_time_zones_keep_the_local_date(time: str) -> None:
    dates = [day + time for day in days("2024-01-01", "2024-03-31")]
    values = prepare_series(dates, [1] * 91, "day").values
    assert str(values.index[0].date()) == "2024-01-01"
    assert (len(values), values.sum()) == (91, 91)


def test_ignores_rows_with_empty_values() -> None:
    dates = days("2024-01-01", "2024-03-31") + [None, "2024-02-01"]
    result = prepare_series(dates, [1] * 91 + [5, None], "day")
    assert result.values.sum() == 91


@pytest.mark.parametrize(
    ("dates", "values", "message"),
    [
        ([], [], "no rows"),
        ([None], [1], "no rows"),
        (["31/05/2024"], [1], "'31/05/2024' is not a date"),
        (["2024-05-31"], ["many"], "must be numbers"),
        (["2024-05-31"], [1], "at least 60 full days"),
        (["2021", "2022", "2023"], [1, 2, 3], "Yearly totals"),
        (["1990-01-05", *days("2024-01-01", "2024-03-31")], [1] * 92, "have no data"),
    ],
)
def test_explains_data_that_cannot_be_used(
    dates: list, values: list, message: str
) -> None:
    with pytest.raises(TimeSeriesError, match=message):
        prepare_series(dates, values, "day")
