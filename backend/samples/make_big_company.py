"""Creates a made-up company database with 60 tables, to test the table search.

Run it from the backend folder: python -m samples.make_big_company
"""

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

BIG_COMPANY_PATH = Path(__file__).parents[1] / "data" / "big_company.sqlite"
ROWS = 40

# One table per line: name, then its columns. Every table also gets an id.
# "customer>customers" is a link: the column customer_id points to customers.id.
# The ending of a name decides the type: _on is a date, and # marks a number.
TABLES = """
customers: full_name, email, phone, city, segment, signed_up_on
customer_addresses: customer>customers, street, city, postal_code
customer_reviews: customer>customers, product>products, stars#, review_text, written_on
loyalty_accounts: customer>customers, points#, tier
sales_orders: customer>customers, store>stores, ordered_on, status, total_amount#
sales_order_lines: order>sales_orders, product>products, quantity#, unit_price#
sales_returns: order_line>sales_order_lines, reason, returned_on, refund_amount#
quotations: customer>customers, valid_until_on, quoted_amount#
discount_codes: code, percent_off#, expires_on
stores: store_name, city, opened_on, floor_area#
products: product_name, category>product_categories, brand>brands, list_price#
product_categories: category_name, description
brands: brand_name, country
product_prices: product>products, price#, starts_on
warehouses: warehouse_name, city, capacity#
stock_levels: product>products, warehouse>warehouses, units_available#
stock_movements: product>products, warehouse>warehouses, units#, direction, moved_on
suppliers: supplier_name, country, contact_email
purchase_orders: supplier>suppliers, ordered_on, expected_on, order_value#
purchase_order_lines: purchase_order>purchase_orders, product>products, unit_cost#
shipments: order>sales_orders, carrier>carriers, shipped_on, delivered_on
carriers: carrier_name, tracking_website
delivery_vehicles: plate_number, model, warehouse>warehouses, mileage#
vehicle_repairs: vehicle>delivery_vehicles, repaired_on, cost#, description
employees: full_name, email, department>departments, job_title, hired_on
departments: department_name, building>office_buildings
salaries: employee>employees, yearly_salary#, starts_on
attendance: employee>employees, worked_on, hours#
leave_requests: employee>employees, leave_type, starts_on, days#, status
performance_reviews: employee>employees, reviewed_on, rating#, comments
training_courses: course_title, provider, duration_hours#
training_enrollments: employee>employees, course>training_courses, completed_on
job_openings: department>departments, title, posted_on
job_applicants: opening>job_openings, full_name, email, applied_on, stage
customer_invoices: order>sales_orders, issued_on, due_on, amount_due#
customer_payments: invoice>customer_invoices, paid_on, amount#, method
supplier_invoices: purchase_order>purchase_orders, received_on, amount#
expense_claims: employee>employees, category, claimed_on, amount#
budgets: department>departments, year#, planned_amount#
ledger_accounts: account_name, account_type
ledger_entries: account>ledger_accounts, posted_on, debit#, credit#
tax_rates: country, rate_percent#
currency_rates: currency, rate_to_inr#, valid_on
bank_accounts: bank_name, balance#
campaigns: campaign_name, channel, starts_on, cost#
email_sends: campaign>campaigns, customer>customers, sent_on, opened#
ad_clicks: campaign>campaigns, clicked_on, clicks#
website_visits: customer>customers, page, visited_on, seconds_on_page#
newsletter_subscribers: email, subscribed_on
support_tickets: customer>customers, agent>employees, subject, opened_on, priority
ticket_messages: ticket>support_tickets, message, sent_on
satisfaction_surveys: ticket>support_tickets, score#, answered_on
help_articles: title, topic, views#
office_buildings: building_name, city, floors#
meeting_rooms: building>office_buildings, room_name, seats#
room_bookings: room>meeting_rooms, employee>employees, booked_on
laptops: employee>employees, model, bought_on, price#
software_licenses: software_name, seats#, renews_on, yearly_cost#
login_events: employee>employees, logged_in_on, success#
system_outages: system_name, started_on, minutes_down#
"""

NAMES = ["Asha Rao", "Ravi Shah", "Neha Iyer", "Arjun Das", "Divya Nair", "Kabir Jain"]
CITIES = ["Pune", "Mumbai", "Delhi", "Bengaluru", "Chennai"]
WORDS = ["Alpha", "Basic", "Classic", "Delta", "Express", "Prime", "Smart", "Urban"]


def parse_tables() -> dict[str, list[str]]:
    """Return each table name with its raw column descriptions."""
    lines = [line.split(": ") for line in TABLES.strip().splitlines()]
    return {name: columns.split(", ") for name, columns in lines}


def make_database(path: Path) -> None:
    """Create the database file. An older one is replaced."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    choose = random.Random(42)  # the same data every time
    connection = sqlite3.connect(path)
    for table, columns in parse_tables().items():
        definitions = ", ".join(["id INTEGER PRIMARY KEY", *map(_definition, columns)])
        connection.execute(f"CREATE TABLE {table} ({definitions})")
        rows = [[i, *(_value(c, choose) for c in columns)] for i in range(1, ROWS + 1)]
        marks = ", ".join("?" * (len(columns) + 1))
        connection.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)
    connection.commit()
    connection.close()


def _definition(column: str) -> str:
    """Turn "customer>customers" or "stars#" into a SQL column definition."""
    if ">" in column:
        name, target = column.split(">")
        return f"{name}_id INTEGER REFERENCES {target}(id)"
    return f"{column.rstrip('#')} {'REAL' if column.endswith('#') else 'TEXT'}"


def _value(column: str, choose: random.Random) -> object:
    """Invent a value that suits the column."""
    if ">" in column:
        return choose.randint(1, ROWS)
    if column == "year#":
        return choose.randint(2023, 2026)
    if column.endswith("#"):
        return choose.randint(1, 500)
    if column.endswith("_on"):
        return str(date(2025, 1, 1) + timedelta(days=choose.randrange(700)))
    if column == "full_name":
        return choose.choice(NAMES)
    if "email" in column:
        return f"person{choose.randint(1, 999)}@example.com"
    if column == "phone":
        return f"+91 90000 {choose.randint(10000, 99999)}"
    if column == "city":
        return choose.choice(CITIES)
    return f"{choose.choice(WORDS)} {column.replace('_', ' ')}"


if __name__ == "__main__":
    make_database(BIG_COMPANY_PATH)
    print(f"Created {BIG_COMPANY_PATH} with {len(parse_tables())} tables.")
