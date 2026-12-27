"""Tests for the XGBoost forecast, on patterns with a known answer."""

import numpy as np
import pandas as pd
import pytest

from app.ml.baseline import baseline_forecast
from app.ml.evaluate import evaluate
from app.ml.timeseries import TimeSeries, future_dates, load_sample
from app.ml.xgboost_model import predict, train, xgboost_forecast


def growing_shop(days: int, start: str = "2024-01-01") -> pd.Series:
    """Sales grow by 1 each day, and weekends sell 100 more."""
    index = pd.date_range(start, periods=days)
    weekend = np.where(index.day_of_week >= 5, 100, 0)
    return pd.Series(200.0 + np.arange(days) + weekend, index=index)


def test_learns_growth_and_busy_weekends() -> None:
    everything = growing_shop(430)
    past = TimeSeries(everything.iloc[:400], "day")
    forecast = xgboost_forecast(past, 30)
    actual = everything.iloc[400:]
    assert forecast.index.equals(actual.index)
    assert np.abs(forecast - actual).max() < 25
    # Trees alone could never go above the highest value they have seen.
    assert forecast.max() > past.values.max()


def test_learns_a_perfectly_regular_pattern() -> None:
    index = pd.date_range("2024-01-01", periods=314)
    everything = pd.Series(500.0 + 100 * (index.day_of_week == 5), index=index)
    forecast = xgboost_forecast(TimeSeries(everything.iloc[:300], "day"), 14)
    assert np.abs(forecast - everything.iloc[300:]).max() < 10


def test_gives_the_same_answer_every_time() -> None:
    past = TimeSeries(growing_shop(100), "day")
    assert xgboost_forecast(past, 5).equals(xgboost_forecast(past, 5))


def test_sales_never_become_negative() -> None:
    index = pd.date_range("2024-01-01", periods=100)
    falling = TimeSeries(pd.Series(np.linspace(100.0, 0, 100), index=index), "day")
    assert xgboost_forecast(falling, 60).min() == 0


def test_features_look_back_the_right_distance() -> None:
    series = growing_shop(100)
    model = train(TimeSeries(series, "day"))
    leftovers = series.to_numpy() - np.polyval(model.trend, np.arange(100))

    # Day 50 may only use earlier days: 1 back, 7 back, and the 28 before it.
    row = model.features.iloc[50]
    assert row["lag_1"] == pytest.approx(leftovers[49])
    assert row["lag_7"] == pytest.approx(leftovers[43])
    assert row["recent_average"] == pytest.approx(leftovers[22:50].mean())
    # The first days have no history, so those features are empty.
    assert model.features["lag_28"].isna().sum() == 28


def test_returns_the_features_behind_each_forecast() -> None:
    model = train(TimeSeries(growing_shop(100), "day"))
    result = predict(model, 10)
    assert list(result.features.columns) == list(model.features.columns)
    assert len(result.features) == 10
    assert not result.features.isna().any().any()


def test_works_with_very_little_history() -> None:
    index = pd.date_range("2024-01-01", periods=12, freq="MS")
    series = TimeSeries(pd.Series(np.arange(12.0), index=index), "month")
    forecast = xgboost_forecast(series, 3)
    assert forecast.index.equals(future_dates(series, 3))
    assert forecast.notna().all()


def test_beats_the_baseline_for_months() -> None:
    sample = load_sample("month")
    xgboost = evaluate(xgboost_forecast, sample, 3)
    baseline = evaluate(baseline_forecast, sample, 3)
    assert xgboost.mae < 0.9 * baseline.mae
    assert xgboost.rmse < 0.9 * baseline.rmse
