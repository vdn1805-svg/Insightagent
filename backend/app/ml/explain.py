"""Explains an XGBoost forecast with SHAP.

SHAP splits each forecast into parts that add up exactly:

    forecast = trend + base value + effect of feature 1 + effect of feature 2 ...

It explains what the model did. It does not prove what causes the numbers.
"""

import sys
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.ml.text import short_number
from app.ml.timeseries import CODES, load_sample
from app.ml.xgboost_model import TrainedModel, XGBoostForecast, predict, train

TREND = "Trend"
RECENT_VALUES = "Recent values"
# Effects can be added together, so related features become one easy reason.
GROUPS = {"weekday": "Day of the week", "month": "Time of year"}


@dataclass
class Reason:
    """How much one thing moved the forecast."""

    name: str
    effect: float  # the average push, up (+) or down (-)
    size: float  # the average push, ignoring the direction
    text: str


@dataclass
class Explanation:
    """The reasons behind a forecast, the strongest first."""

    trend_text: str
    reasons: list[Reason]
    parts: pd.DataFrame  # one row per period. The columns add up to the forecast.


def explain(model: TrainedModel, forecast: XGBoostForecast) -> Explanation:
    """Calculate and describe what moved each forecast."""
    # Loaded here because it is slow and only needed for explanations.
    import shap

    result = shap.TreeExplainer(model.trees)(forecast.features)
    effects = pd.DataFrame(
        result.values, index=forecast.features.index, columns=forecast.features.columns
    )
    grouped = effects.T.groupby(lambda name: GROUPS.get(name, RECENT_VALUES)).sum().T

    start = len(model.series.values)
    line = np.polyval(model.trend, np.arange(start, start + len(effects)))
    parts = grouped.copy()
    parts.insert(0, TREND, line + result.base_values)

    reasons = [_describe(name, grouped[name]) for name in grouped.columns]
    reasons.sort(key=lambda reason: reason.size, reverse=True)
    return Explanation(_describe_trend(model, parts[TREND]), reasons, parts)


def _describe_trend(model: TrainedModel, level: pd.Series) -> str:
    """Describe the growth line."""
    slope = model.trend[0]
    direction = "rising" if slope >= 0 else "falling"
    return (
        f"The trend is {direction} by about {short_number(abs(slope))} per "
        f"{model.series.frequency}, which sets a starting level of "
        f"{short_number(level.mean())}."
    )


def _describe(name: str, effects: pd.Series) -> Reason:
    """Put one reason into words."""
    size = float(effects.abs().mean())
    if name == "Day of the week":
        by_name = effects.groupby(effects.index.day_name()).mean()
    elif name == "Time of year":
        by_name = effects.groupby(effects.index.month_name()).mean()
    else:
        by_name = pd.Series(dtype=float)

    average = float(effects.mean())
    change = short_number(average, sign=True)
    if len(by_name) > 1:
        high, low = by_name.idxmax(), by_name.idxmin()
        text = (
            f"{name}: {high} is highest ({short_number(by_name[high], sign=True)}) "
            f"and {low} is lowest ({short_number(by_name[low], sign=True)})."
        )
    elif len(by_name) == 1:
        text = f"{name}: {by_name.index[0]} changes the forecast by {change}."
    else:
        text = f"{name}: they change the forecast by {change} on average."
    return Reason(name, average, size, text)


if __name__ == "__main__":
    from app.ml.evaluate import DEFAULT_HORIZON

    chosen = sys.argv[1] if len(sys.argv) > 1 else "day"
    if chosen not in CODES:
        sys.exit("Usage: python -m app.ml.explain [day|week|month]")
    trained = train(load_sample(chosen))
    predicted = predict(trained, DEFAULT_HORIZON[chosen])
    explanation = explain(trained, predicted)
    print(explanation.trend_text)
    for reason in explanation.reasons:
        print(f"- {reason.text}")
    print("\nHow the first 7 forecasts add up:")
    table = explanation.parts.head(7).round(0).astype(int)
    table["= Forecast"] = predicted.values.head(7).round(0).astype(int)
    table.index = table.index.strftime("%a %d %b")
    print(table.to_string())
