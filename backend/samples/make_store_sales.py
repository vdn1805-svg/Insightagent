"""Creates store_sales.csv: three years of made-up orders for Phase 2.

The data has patterns that a model can learn:
- sales grow slowly over time
- weekends are busier than weekdays
- October and November are the busiest months

It also hides 8 unusual orders for the anomaly detection step to find.
The random seed is fixed, so the file is the same every time.
"""

import csv
from datetime import date, timedelta
from pathlib import Path

import numpy as np

CSV_PATH = Path(__file__).with_name("store_sales.csv")
FIRST_DAY = date(2023, 12, 1)
LAST_DAY = date(2026, 11, 30)
SEED = 42

PRICES = {"Notebook": 80, "Water Bottle": 350, "Backpack": 1200, "Desk Lamp": 900}
PRODUCT_CHANCES = [0.4, 0.3, 0.15, 0.15]
CITIES = ["Pune", "Mumbai", "Delhi", "Bengaluru"]

BULK_ORDERS = 4  # far too many items
WRONG_AMOUNTS = 4  # the amount is 10 times too high, like a typing mistake


def expected_orders(day: date) -> float:
    """Return the average number of orders for a day."""
    progress = (day - FIRST_DAY) / (LAST_DAY - FIRST_DAY)  # 0 at the start, 1 at the end
    growth = 1 + 0.5 * progress
    weekend = 1.5 if day.weekday() >= 5 else 1.0
    festival = 1.3 if day.month in (10, 11) else 1.0
    return 5 * growth * weekend * festival


def make_orders() -> tuple[list[dict], set[int]]:
    """Return all orders and the ids of the hidden unusual ones."""
    random = np.random.default_rng(SEED)
    products = list(PRICES)
    orders = []
    for offset in range((LAST_DAY - FIRST_DAY).days + 1):
        day = FIRST_DAY + timedelta(days=offset)
        for _ in range(random.poisson(expected_orders(day))):
            product = products[random.choice(len(products), p=PRODUCT_CHANCES)]
            quantity = int(random.integers(1, 5))
            orders.append(
                {
                    "Order ID": 10001 + len(orders),
                    "Order Date": day.isoformat(),
                    "City": CITIES[random.integers(len(CITIES))],
                    "Product": product,
                    "Quantity": quantity,
                    "Unit Price": PRICES[product],
                    "Amount": quantity * PRICES[product],
                }
            )

    count = BULK_ORDERS + WRONG_AMOUNTS
    chosen = random.choice(len(orders), size=count, replace=False)
    for index in chosen[:BULK_ORDERS]:
        orders[index]["Quantity"] = int(random.integers(20, 31))
        orders[index]["Amount"] = orders[index]["Quantity"] * orders[index]["Unit Price"]
    for index in chosen[BULK_ORDERS:]:
        orders[index]["Amount"] *= 10
    return orders, {orders[index]["Order ID"] for index in chosen}


if __name__ == "__main__":
    all_orders, unusual = make_orders()
    with CSV_PATH.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(all_orders[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_orders)
    print(f"Wrote {len(all_orders)} orders to {CSV_PATH.name}")
    print("Hidden unusual orders:")
    for order in all_orders:
        if order["Order ID"] in unusual:
            print("  " + ", ".join(str(value) for value in order.values()))
