"""Tests for Prophet and for choosing the best model."""

import numpy as np
import pandas as pd
import pytest

from app.ml import forecast
from app.ml.evaluate import Score
from app.ml.forecast import choose_model, make_forecast
from app.ml.prophet_model import prophet_forecast
from app.ml.timeseries import TimeSeries, future_dates, load_sample


def daily(values: np.ndarray) -> TimeSeries:
    index = pd.date_range("2024-01-01", periods=len(values))
    return TimeSeries(pd.Series(values, index=index, dtype=float), "day")


def score(mae: float) -> Score:
    return Score(mae, mae, mae, 1, pd.DataFrame())


@pytest.mark.parametrize(
    ("maes", "expected"),
    [
        ({"Baseline": 100, "XGBoost": 80, "Prophet": 90}, "XGBoost"),
        ({"Baseline": 100, "XGBoost": 95, "Prophet": 90}, "Prophet"),
        ({"Baseline": 100, "XGBoost": 120, "Prophet": 110}, "Baseline"),
        ({"Baseline": 100, "XGBoost": 99, "Prophet": 110}, "Baseline"),  # too close
        ({"Baseline": 0, "XGBoost": 0, "Prophet": 5}, "Baseline"),
        ({"Baseline": 100}, "Baseline"),
    ],
)
def test_chooses_the_best_model(maes: dict[str, float], expected: str) -> None:
    assert choose_model({name: score(mae) for name, mae in maes.items()}) == expected


def test_prophet_learns_growth_and_busy_weekends() -> None:
    days = np.arange(130)
    values = 200 + days + np.where(days % 7 >= 5, 100, 0)
    predicted = prophet_forecast(daily(values[:100]), 30)
    assert np.abs(predicted.to_numpy() - values[100:]).max() < 15


def test_prophet_never_predicts_negative_sales() -> None:
    assert prophet_forecast(daily(np.linspace(100, 0, 100)), 60).min() == 0


def test_forecast_for_the_sample_shop() -> None:
    sample = load_sample("month")
    result = make_forecast(sample)
    assert result.model != "Baseline"
    assert set(result.scores) == {"Baseline", "XGBoost", "Prophet"}
    assert result.values.index.equals(future_dates(sample, 3))
    assert (result.values["low"] < result.values["predicted"]).all()
    assert (result.values["predicted"] < result.values["high"]).all()


def test_continues_if_a_model_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(series: TimeSeries, periods: int) -> pd.Series:
        raise RuntimeError("no luck")

    monkeypatch.setitem(forecast.MODELS, "XGBoost", broken)
    monkeypatch.setitem(forecast.MODELS, "Prophet", broken)
    result = make_forecast(daily(np.arange(100)), 7)
    assert result.model == "Baseline"
    assert list(result.scores) == ["Baseline"]


def test_likely_range_covers_most_test_mistakes() -> None:
    mistakes = pd.DataFrame({"actual": np.arange(1.0, 101), "predicted": 0.0})
    margin = forecast._likely_mistake(Score(0, 0, 0, 1, mistakes))
    assert (mistakes["actual"] <= margin).mean() == 0.8
