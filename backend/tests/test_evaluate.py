"""Tests for the baseline forecast and the scoring."""

import pandas as pd
import pytest

from app.ml.baseline import baseline_forecast
from app.ml.evaluate import evaluate
from app.ml.timeseries import Frequency, TimeSeries, TimeSeriesError, future_dates


def make(values: list[float], frequency: Frequency = "day") -> TimeSeries:
    """Build a series that starts on Monday 2024-01-01."""
    code = {"day": "D", "week": "W-MON", "month": "MS"}[frequency]
    index = pd.date_range("2024-01-01", periods=len(values), freq=code)
    return TimeSeries(pd.Series(values, index=index, dtype=float), frequency)


def test_future_dates_continue_after_the_last_period() -> None:
    assert str(future_dates(make([1] * 31), 1)[0].date()) == "2024-02-01"
    assert str(future_dates(make([1] * 2, "week"), 1)[0].date()) == "2024-01-15"
    assert str(future_dates(make([1] * 12, "month"), 2)[1].date()) == "2025-02-01"


def test_daily_baseline_averages_the_same_weekday() -> None:
    # Four weeks. The second value of each week is 10, 20, 30 and 40.
    values = [value for week in (10, 20, 30, 40) for value in [1, week, 1, 1, 1, 1, 1]]
    forecast = baseline_forecast(make(values), 9)
    assert forecast.tolist() == [1, 25, 1, 1, 1, 1, 1, 1, 25]
    assert forecast.index[0].day_name() == "Monday"


def test_monthly_baseline_repeats_last_year() -> None:
    forecast = baseline_forecast(make(list(range(24)), "month"), 3)
    assert forecast.tolist() == [12, 13, 14]


def test_a_perfect_pattern_has_no_error() -> None:
    score = evaluate(baseline_forecast, make([5, 6, 7, 8, 9, 1, 2] * 30), 30)
    assert (score.mae, score.rmse, score.error_percent) == (0, 0, 0)
    assert score.rounds == 4
    assert len(score.predictions) == 120


def test_scores_are_calculated_correctly() -> None:
    def always_ten(series: TimeSeries, periods: int) -> pd.Series:
        return pd.Series(10.0, index=future_dates(series, periods))

    # 30 days to learn from, then a test on 12 and 6: mistakes of 2 and 4.
    score = evaluate(always_ten, make([10] * 30 + [12, 6]), 2)
    assert score.mae == 3
    assert score.rmse == pytest.approx(10**0.5)  # the root of (4 + 16) / 2
    assert score.error_percent == pytest.approx(100 * 6 / 18)


def test_a_model_never_sees_the_future() -> None:
    series = make(list(range(200)))
    seen: list[pd.Timestamp] = []

    def spy(past: TimeSeries, periods: int) -> pd.Series:
        seen.append(past.values.index[-1])
        return baseline_forecast(past, periods)

    score = evaluate(spy, series, 30)
    first_test_days = score.predictions.index[::30]
    assert len(seen) == 4
    for last_seen, first_test in zip(sorted(seen), first_test_days):
        assert first_test - last_seen == pd.Timedelta(days=1)
    # The newest data must be part of the test.
    assert score.predictions.index[-1] == series.values.index[-1]


def test_uses_fewer_rounds_when_history_is_short() -> None:
    assert evaluate(baseline_forecast, make([1] * 60), 30).rounds == 1
    with pytest.raises(TimeSeriesError, match="Ask for a shorter forecast"):
        evaluate(baseline_forecast, make([1] * 60), 45)


def test_all_zero_sales_do_not_crash() -> None:
    assert evaluate(baseline_forecast, make([0] * 90), 30).error_percent == 0
