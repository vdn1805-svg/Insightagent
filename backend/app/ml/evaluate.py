"""Scores a forecasting model on data it has not seen."""

import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, root_mean_squared_error

from app.ml.baseline import baseline_forecast
from app.ml.timeseries import CODES, Frequency, TimeSeries, TimeSeriesError, load_sample

# Every model has this form: it gets the past and returns the next periods.
Forecaster = Callable[[TimeSeries, int], pd.Series]

# How far ahead to forecast if the user does not say.
DEFAULT_HORIZON: dict[Frequency, int] = {"day": 30, "week": 8, "month": 3}

# The least history a model may be trained on during a test.
MIN_TRAINING: dict[Frequency, int] = {"day": 30, "week": 26, "month": 12}
MAX_ROUNDS = 4


@dataclass
class Score:
    """How far the forecasts were from the real values. Lower is better."""

    mae: float  # the average mistake
    rmse: float  # like MAE, but big mistakes count more
    error_percent: float  # the total mistake as a share of the total sales
    rounds: int
    predictions: pd.DataFrame  # columns: actual, predicted


def evaluate(forecast: Forecaster, series: TimeSeries, horizon: int) -> Score:
    """Let a model forecast several past periods and compare with what happened.

    In each round the model gets only the data before the test period, exactly
    as it would in real life:

        round 1:  [ train        ][ test ]
        round 2:  [ train              ][ test ]
        round 3:  [ train                    ][ test ]
    """
    rounds = _count_rounds(series, horizon)

    def run_round(number: int) -> pd.DataFrame:
        cut = len(series.values) - number * horizon
        past = replace(series, values=series.values.iloc[:cut])
        actual = series.values.iloc[cut : cut + horizon]
        return pd.DataFrame({"actual": actual, "predicted": forecast(past, horizon)})

    # The rounds do not depend on each other, so run them at the same time.
    with ThreadPoolExecutor(rounds) as pool:
        tests = list(pool.map(run_round, range(rounds, 0, -1)))
    return _score(pd.concat(tests), rounds)


def _count_rounds(series: TimeSeries, horizon: int) -> int:
    """Use up to 4 rounds, as long as enough training data is left."""
    least = MIN_TRAINING[series.frequency]
    rounds = min(MAX_ROUNDS, (len(series.values) - least) // horizon)
    if rounds < 1:
        raise TimeSeriesError(
            f"There is too little history to test a forecast of {horizon} "
            f"{series.frequency}s. Ask for a shorter forecast."
        )
    return rounds


def _score(predictions: pd.DataFrame, rounds: int) -> Score:
    """Calculate the error measures."""
    actual, predicted = predictions["actual"], predictions["predicted"]
    total = np.abs(actual).sum()
    mistakes = np.abs(actual - predicted).sum()
    return Score(
        mae=float(mean_absolute_error(actual, predicted)),
        rmse=float(root_mean_squared_error(actual, predicted)),
        error_percent=float(100 * mistakes / total) if total else 0.0,
        rounds=rounds,
        predictions=predictions,
    )


if __name__ == "__main__":
    chosen = sys.argv[1] if len(sys.argv) > 1 else "day"
    if chosen not in CODES:
        sys.exit("Usage: python -m app.ml.evaluate [day|week|month]")
    sample = load_sample(chosen)
    ahead = DEFAULT_HORIZON[chosen]
    score = evaluate(baseline_forecast, sample, ahead)
    print(f"Baseline, forecasting {ahead} {chosen}s ahead, {score.rounds} rounds:")
    print(f"  average {chosen}:  {sample.values.mean():>9,.0f}")
    print(f"  MAE:          {score.mae:>9,.0f}")
    print(f"  RMSE:         {score.rmse:>9,.0f}")
    print(f"  error:        {score.error_percent:>8.1f}%")
