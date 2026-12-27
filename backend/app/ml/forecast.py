"""Compares the models on a dataset and forecasts with the best one."""

import logging
import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.ml.baseline import baseline_forecast
from app.ml.evaluate import DEFAULT_HORIZON, Forecaster, Score, evaluate
from app.ml.explain import Explanation, explain
from app.ml.prophet_model import prophet_forecast
from app.ml.timeseries import CODES, TimeSeries, load_sample
from app.ml.xgboost_model import predict, train, xgboost_forecast

logger = logging.getLogger(__name__)

BASELINE = "Baseline"
XGBOOST = "XGBoost"
MODELS: dict[str, Forecaster] = {
    BASELINE: baseline_forecast,
    XGBOOST: xgboost_forecast,
    "Prophet": prophet_forecast,
}

# A model must be at least this much better than the baseline to be chosen.
# A smaller win may only be luck, and the baseline is easier to explain.
NEEDED_IMPROVEMENT = 0.02

# The likely range contains the real value about this often.
RANGE_SHARE = 0.8


@dataclass
class Forecast:
    """The forecast from the best model, and how all models scored."""

    model: str
    values: pd.DataFrame  # columns: predicted, low, high
    scores: dict[str, Score]
    explanation: Explanation | None  # only for XGBoost, the model SHAP explains


def make_forecast(series: TimeSeries, horizon: int | None = None) -> Forecast:
    """Score every model on the past, then forecast with the best one."""
    horizon = horizon or DEFAULT_HORIZON[series.frequency]
    # Testing on 1 period would be mostly luck, so test on at least the default.
    test_horizon = max(horizon, DEFAULT_HORIZON[series.frequency])
    scores = _score_models(series, test_horizon)
    best = choose_model(scores)

    # The tests hid the newest data. The final forecast uses all of it.
    explanation = None
    if best == XGBOOST:
        trained = train(series)
        result = predict(trained, horizon)
        predicted, explanation = result.values, explain(trained, result)
    else:
        predicted = MODELS[best](series, horizon)
    margin = _likely_mistake(scores[best])
    low = predicted - margin
    if series.values.min() >= 0:
        low = low.clip(lower=0)
    values = pd.DataFrame(
        {"predicted": predicted, "low": low, "high": predicted + margin}
    )
    return Forecast(best, values, scores, explanation)


def choose_model(scores: dict[str, Score]) -> str:
    """Return the model with the lowest MAE, but prefer the baseline if it is close."""
    best = min(scores, key=lambda name: scores[name].mae)
    limit = scores[BASELINE].mae * (1 - NEEDED_IMPROVEMENT)
    return best if scores[best].mae < limit else BASELINE


def _score_models(series: TimeSeries, horizon: int) -> dict[str, Score]:
    """Test every model. If an ML model fails, continue without it."""
    scores = {BASELINE: evaluate(baseline_forecast, series, horizon)}
    for name, model in MODELS.items():
        if name == BASELINE:
            continue
        try:
            scores[name] = evaluate(model, series, horizon)
        except Exception:  # the libraries raise many different errors
            logger.warning("%s failed and was left out.", name, exc_info=True)
    return scores


def _likely_mistake(score: Score) -> float:
    """Return the mistake size that 80% of the test forecasts stayed within."""
    mistakes = (score.predictions["actual"] - score.predictions["predicted"]).abs()
    return float(np.quantile(mistakes, RANGE_SHARE))


if __name__ == "__main__":
    chosen = sys.argv[1] if len(sys.argv) > 1 else "month"
    if chosen not in CODES:
        sys.exit("Usage: python -m app.ml.forecast [day|week|month]")
    result = make_forecast(load_sample(chosen))
    print(f"{'Model':<10}{'MAE':>9}{'RMSE':>9}{'Error':>8}")
    for name, score in result.scores.items():
        mark = "  <- chosen" if name == result.model else ""
        print(
            f"{name:<10}{score.mae:>9,.0f}{score.rmse:>9,.0f}"
            f"{score.error_percent:>7.1f}%{mark}"
        )
    print(f"\nForecast with {result.model}:")
    for start, row in result.values.iterrows():
        print(
            f"  {start.date()}  {row.predicted:>9,.0f}"
            f"   likely {row.low:,.0f} to {row.high:,.0f}"
        )
    if result.explanation:
        print(f"\nWhy:\n{result.explanation.trend_text}")
        for reason in result.explanation.reasons:
            print(f"- {reason.text}")
