"""Tests for the SHAP explanation, on patterns with a known answer."""

import numpy as np
import pandas as pd
import pytest

from app.ml.explain import Explanation, explain
from app.ml.forecast import make_forecast
from app.ml.text import short_number
from app.ml.timeseries import TimeSeries, load_sample
from app.ml.xgboost_model import XGBoostForecast, predict, train


def explain_series(values: np.ndarray) -> tuple[Explanation, XGBoostForecast]:
    index = pd.date_range("2024-01-01", periods=len(values))
    model = train(TimeSeries(pd.Series(values, index=index, dtype=float), "day"))
    forecast = predict(model, 14)
    return explain(model, forecast), forecast


def test_the_parts_add_up_to_the_forecast() -> None:
    days = np.arange(300)
    noise = np.random.default_rng(0).normal(0, 20, 300)
    result, forecast = explain_series(500 + days + 100 * (days % 7 == 5) + noise)
    np.testing.assert_allclose(result.parts.sum(axis=1), forecast.values, rtol=1e-3)


def test_finds_the_busy_saturday() -> None:
    days = np.arange(300)  # starts on a Monday, so day 5 is a Saturday
    result, _ = explain_series(500 + 100 * (days % 7 == 5))
    # The weekday and "7 days ago" both reveal a Saturday, so look at their sum.
    effects = result.parts.drop(columns="Trend").sum(axis=1)
    by_day = effects.groupby(effects.index.day_name()).mean()
    assert by_day.idxmax() == "Saturday"
    assert by_day["Saturday"] - by_day["Monday"] == pytest.approx(100, abs=10)


def test_reasons_are_sorted_by_size() -> None:
    model = train(load_sample("day"))
    result = explain(model, predict(model, 30))
    sizes = [reason.size for reason in result.reasons]
    assert sizes == sorted(sizes, reverse=True)
    assert {reason.name for reason in result.reasons} == {
        "Day of the week",
        "Recent values",
        "Time of year",
    }


@pytest.mark.parametrize(("slope", "word"), [(2, "rising"), (-2, "falling")])
def test_describes_the_trend(slope: int, word: str) -> None:
    result, _ = explain_series(1000 + slope * np.arange(100))
    assert result.trend_text.startswith(f"The trend is {word} by about 2 per day")


def test_only_an_xgboost_forecast_gets_shap_reasons() -> None:
    days = make_forecast(load_sample("day"))
    assert days.model == "XGBoost"
    assert days.explanation is not None
    np.testing.assert_allclose(
        days.explanation.parts.sum(axis=1), days.values["predicted"], rtol=1e-3
    )
    weeks = make_forecast(load_sample("week"))
    assert weeks.model == "Baseline"
    assert weeks.explanation is None


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (351_737.01, "351,737"),
        (100, "100"),
        (37.62, "37.6"),
        (2.0, "2"),
        (0.0519, "0.052"),
        (0, "0"),
    ],
)
def test_small_numbers_keep_their_decimals(value: float, text: str) -> None:
    assert short_number(value) == text


def test_shows_the_sign_of_an_effect() -> None:
    assert short_number(302.4, sign=True) == "+302"
    assert short_number(-0.5, sign=True) == "-0.5"
