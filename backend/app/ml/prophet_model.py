"""Forecasts with Prophet: a bending trend plus weekly and yearly patterns."""

import logging

import pandas as pd

from app.ml.timeseries import TimeSeries, future_dates

DAYS_IN_TWO_YEARS = 730

# How detailed the yearly pattern may be. Prophet's default is 10, but with only
# a few years of data that is enough freedom to memorize the noise.
YEARLY_DETAIL = 3


def prophet_forecast(series: TimeSeries, periods: int) -> pd.Series:
    """Train Prophet and forecast the next periods."""
    # Hide status messages, such as a missing plotting library we do not use.
    # Real problems still raise an exception.
    logging.getLogger("prophet.plot").setLevel(logging.CRITICAL)

    # Loaded here because it is slow and only needed for forecasts.
    from prophet import Prophet

    # Prophet sets its own level while loading, so change it afterwards.
    for name in ("prophet", "cmdstanpy"):
        logging.getLogger(name).setLevel(logging.ERROR)

    dates = future_dates(series, periods)
    history = dates[0] - series.values.index[0]
    model = Prophet(
        daily_seasonality=False,
        weekly_seasonality=series.frequency == "day",
        # A yearly pattern can only be seen if it happened at least twice.
        yearly_seasonality=YEARLY_DETAIL if history.days >= DAYS_IN_TWO_YEARS else False,
        uncertainty_samples=0,  # we measure the likely range ourselves
    )
    model.fit(pd.DataFrame({"ds": series.values.index, "y": series.values.to_numpy()}))
    predicted = model.predict(pd.DataFrame({"ds": dates}))["yhat"].to_numpy()
    if series.values.min() >= 0:
        predicted = predicted.clip(min=0)  # sales cannot be negative
    return pd.Series(predicted, index=dates)
