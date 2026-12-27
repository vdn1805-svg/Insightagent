"""Tests for finding unusual rows."""

import numpy as np
import pytest

from app.ml.anomalies import AnomalyError, find_anomalies
from samples.make_store_sales import make_orders


def normal_rows(count: int = 300) -> list[dict]:
    random = np.random.default_rng(1)
    return [
        {"id": i, "city": "Pune", "price": float(p), "weight": float(w)}
        for i, (p, w) in enumerate(random.uniform(100, 200, (count, 2)))
    ]


def test_finds_exactly_the_hidden_orders() -> None:
    orders, hidden = make_orders()
    result = find_anomalies(orders)
    assert {item.row["Order ID"] for item in result.anomalies} == hidden
    assert result.total == 8
    assert result.columns == ["Quantity", "Unit Price", "Amount"]


def test_explains_why_an_order_is_unusual() -> None:
    orders, _ = make_orders()
    reasons = {a.row["Order ID"]: a.reason for a in find_anomalies(orders).anomalies}
    # 21 notebooks: the amount is normal, only the quantity is strange.
    assert reasons[17424] == "quantity is 21 (usually 1 to 4)"
    # 1 bottle for 3,500: every value is normal alone.
    assert reasons[12347] == (
        "Each value is normal, but not together: "
        "quantity 1, unit price 350, amount 3,500"
    )


def test_explains_a_lonely_value_in_a_single_column() -> None:
    # Two groups with a big gap between them, and one row inside the gap.
    rows = [{"total": 10.0 + i % 7} for i in range(200)]
    rows += [{"total": 90.0 + i % 7} for i in range(200)] + [{"total": 50.0}]
    [found] = find_anomalies(rows).anomalies
    assert found.reason == "total is 50, and few rows have a similar value"


def test_finds_nothing_in_ordinary_data() -> None:
    result = find_anomalies(normal_rows())
    assert (result.total, result.anomalies) == (0, [])


def test_finds_values_that_are_too_low() -> None:
    rows = normal_rows()
    rows[7]["price"] = -500.0
    [found] = find_anomalies(rows).anomalies
    assert found.row["id"] == 7
    assert found.reason.startswith("price is -500 (usually")


def test_ignores_ids_even_without_an_id_name() -> None:
    rows = [{**row, "ticket": 5000 + i} for i, row in enumerate(normal_rows())]
    assert find_anomalies(rows).columns == ["price", "weight"]


@pytest.mark.parametrize(
    ("name", "is_id"),
    [
        ("id", True),
        ("Order ID", True),
        ("order_no", True),
        ("InvoiceId", True),
        ("paid", False),
        ("Amount Paid", False),
    ],
)
def test_recognizes_ids_by_name(name: str, is_id: bool) -> None:
    rows = [{**row, name: row["price"] * 2} for row in normal_rows()]
    assert (name not in find_anomalies(rows).columns) == is_id


def test_an_empty_value_is_not_unusual() -> None:
    rows = normal_rows()
    rows[3]["price"] = None
    assert find_anomalies(rows).total == 0


def test_shows_the_strangest_rows_first_and_not_too_many() -> None:
    rows = normal_rows(2000)
    for i in range(25):
        rows[i]["price"] = 1000.0 + 200 * i
    result = find_anomalies(rows)
    assert len(result.anomalies) == 20
    assert result.total >= 20
    scores = [item.score for item in result.anomalies]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (normal_rows(10), "at least 50 rows, but there are only 10"),
        ([], "only 0"),
        ([{"id": i, "city": "Pune", "vat": 5} for i in range(60)], "no number columns"),
    ],
)
def test_explains_data_that_cannot_be_checked(rows: list[dict], message: str) -> None:
    with pytest.raises(AnomalyError, match=message):
        find_anomalies(rows)
