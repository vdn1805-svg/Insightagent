"""Forecasts with XGBoost: a straight line for growth, plus trees for the patterns.

Decision trees can only repeat values like those they were trained on, so they
cannot predict growth. The line carries the growth, and XGBoost learns what is
left over: busy weekdays, busy months and recent ups and downs.
"""

import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from app.ml.timeseries import CODES, Frequency, TimeSeries, future_dates, load_sample

# How many periods to look back, for example the same weekday last week (7).
LAGS: dict[Frequency, list[int]] = {
    "day": [1, 7, 14, 28],
    "week": [1, 2, 4, 52],
    "month": [1, 2, 3, 12],
}
# How many recent periods to average.
RECENT: dict[Frequency, int] = {"day": 28, "week": 8, "month": 3}

# Small, slow-learning trees: with little data, big ones memorize the noise.
# "exact" splits halfway between two values. The faster default splits on a
# known value, so a Saturday a tiny bit below normal looked like a weekday.
SETTINGS = {
    "tree_method": "exact",
    "n_estimators": 200,
    "learning_rate": 0.05,
    "max_depth": 3,
    "min_child_weight": 3,
    "subsample": 0.8,
    "random_state": 0,
    "n_jobs": 1,  # the data is small, so extra threads only slow it down
}


@dataclass
class TrainedModel:
    """Everything needed to forecast, and later to explain the forecast."""

    series: TimeSeries
    trend: np.ndarray  # the slope and start of the line
    trees: XGBRegressor
    features: pd.DataFrame  # what the trees were trained on


@dataclass
class XGBoostForecast:
    """The forecast and the features that each value was based on."""

    values: pd.Series
    features: pd.DataFrame


def train(series: TimeSeries) -> TrainedModel:
    """Fit the line first, then train XGBoost on what the line cannot explain."""
    values = series.values.to_numpy()
    positions = np.arange(len(values))
    trend = np.polyfit(positions, values, deg=1)
    leftovers = values - np.polyval(trend, positions)

    rows = [
        _features(date, leftovers[:position], series.frequency)
        for position, date in enumerate(series.values.index)
    ]
    features = pd.DataFrame(rows, index=series.values.index, dtype=float)
    trees = XGBRegressor(**SETTINGS)
    trees.fit(features, leftovers)
    return TrainedModel(series, trend, trees, features)


def predict(model: TrainedModel, periods: int) -> XGBoostForecast:
    """Forecast one period at a time, using each forecast as input for the next."""
    values = model.series.values.to_numpy()
    leftovers = list(values - np.polyval(model.trend, np.arange(len(values))))
    dates = future_dates(model.series, periods)

    rows = []
    for date in dates:
        row = _features(date, np.array(leftovers), model.series.frequency)
        rows.append(row)
        leftovers.append(float(model.trees.predict(pd.DataFrame([row], dtype=float))[0]))

    positions = np.arange(len(values), len(values) + periods)
    forecast = np.polyval(model.trend, positions) + leftovers[-periods:]
    if values.min() >= 0:
        forecast = forecast.clip(min=0)  # sales cannot be negative
    return XGBoostForecast(
        values=pd.Series(forecast, index=dates),
        features=pd.DataFrame(rows, index=dates, dtype=float),
    )


def xgboost_forecast(series: TimeSeries, periods: int) -> pd.Series:
    """Train and forecast in one call, in the form that evaluate() expects."""
    return predict(train(series), periods).values


def _features(
    date: pd.Timestamp, past: np.ndarray, frequency: Frequency
) -> dict[str, float]:
    """Describe one period using only the calendar and what came before it."""
    row: dict[str, float] = {"month": date.month}
    if frequency == "day":
        row["weekday"] = date.day_of_week  # Monday is 0
    # XGBoost accepts missing values, so early periods can stay in the training.
    for lag in LAGS[frequency]:
        row[f"lag_{lag}"] = past[-lag] if len(past) >= lag else np.nan
    count = RECENT[frequency]
    row["recent_average"] = past[-count:].mean() if len(past) >= count else np.nan
    return row


if __name__ == "__main__":
    from app.ml.baseline import baseline_forecast
    from app.ml.evaluate import DEFAULT_HORIZON, evaluate

    chosen = sys.argv[1] if len(sys.argv) > 1 else "month"
    if chosen not in CODES:
        sys.exit("Usage: python -m app.ml.xgboost_model [day|week|month]")
    sample = load_sample(chosen)
    ahead = DEFAULT_HORIZON[chosen]
    print(f"Next {ahead} {chosen}s:")
    for start, value in xgboost_forecast(sample, ahead).items():
        print(f"  {start.date()}  {value:>9,.0f}")
    print(f"\n{'Model':<10}{'MAE':>9}{'RMSE':>9}{'Error':>8}")
    for name, model in [("Baseline", baseline_forecast), ("XGBoost", xgboost_forecast)]:
        score = evaluate(model, sample, ahead)
        print(
            f"{name:<10}{score.mae:>9,.0f}{score.rmse:>9,.0f}{score.error_percent:>7.1f}%"
        )
