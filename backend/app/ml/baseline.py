"""The simplest reasonable forecast. A real model must beat it to be useful."""

import numpy as np
import pandas as pd

from app.ml.timeseries import Frequency, TimeSeries, future_dates

# (length of the repeating pattern, how many past patterns to average)
PATTERNS: dict[Frequency, tuple[int, int]] = {
    "day": (7, 4),  # next Monday = average of the last 4 Mondays
    "week": (1, 4),  # next week = average of the last 4 weeks
    "month": (12, 1),  # next May = last May
}


def baseline_forecast(series: TimeSeries, periods: int) -> pd.Series:
    """Repeat the recent past into the future."""
    length, count = PATTERNS[series.frequency]
    recent = series.values.to_numpy()[-length * count :]
    pattern = recent.reshape(count, length).mean(axis=0)
    # np.resize repeats the pattern until there are enough values.
    return pd.Series(np.resize(pattern, periods), index=future_dates(series, periods))
