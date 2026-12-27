"""Checks that the ML libraries run on this computer, and the sample data."""

import csv

import numpy as np
import pandas as pd
import shap
from prophet import Prophet
from sklearn.ensemble import IsolationForest
from xgboost import XGBRegressor

from samples.make_store_sales import CSV_PATH, PRICES, make_orders


def test_xgboost_and_shap_work_together() -> None:
    x = pd.DataFrame({"useful": np.arange(50.0), "useless": np.zeros(50)})
    y = 3 * x["useful"] + 7
    model = XGBRegressor(n_estimators=20, random_state=0).fit(x, y)

    explanation = shap.TreeExplainer(model)(x)

    # SHAP splits each prediction into a base value plus one part per column.
    rebuilt = explanation.base_values + explanation.values.sum(axis=1)
    np.testing.assert_allclose(rebuilt, model.predict(x), rtol=1e-3)
    assert np.abs(explanation.values[:, 1]).max() == 0  # "useless" has no effect


def test_prophet_learns_a_trend() -> None:
    days = pd.date_range("2024-01-01", periods=60)
    model = Prophet().fit(pd.DataFrame({"ds": days, "y": np.arange(60.0)}))
    future = model.make_future_dataframe(periods=1)
    prediction = model.predict(future)["yhat"].iloc[-1]
    assert abs(prediction - 60) < 3


def test_isolation_forest_finds_an_outlier() -> None:
    values = np.append(np.random.default_rng(0).normal(10, 1, 200), 100)
    labels = IsolationForest(random_state=0).fit_predict(values.reshape(-1, 1))
    assert labels[-1] == -1  # -1 means unusual


def test_the_sample_file_matches_its_script() -> None:
    orders, unusual = make_orders()
    with CSV_PATH.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows == [{key: str(value) for key, value in o.items()} for o in orders]
    assert len(unusual) == 8


def test_only_the_hidden_orders_are_unusual() -> None:
    orders, unusual = make_orders()
    strange = {
        order["Order ID"]
        for order in orders
        if order["Quantity"] > 4
        or order["Amount"] != order["Quantity"] * PRICES[order["Product"]]
    }
    assert strange == unusual
