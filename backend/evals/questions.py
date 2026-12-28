"""Questions about the 60-table company, each with the tables its answer needs.

They were written before the search was measured on them. The practice questions may
be used to improve the search. The final questions only check the result, because a
search that was tuned on a question will of course do well on it.
"""

PRACTICE: dict[str, set[str]] = {
    "How much did each customer pay us last year?": {"customer_payments"},
    "Which products do we have to restock soon?": {"stock_levels", "products"},
    "What is the average salary per department?": {
        "salaries", "employees", "departments",
    },
    "Who was off sick the most?": {"leave_requests", "employees"},
    "Which supplier sends us the largest bills?": {
        "supplier_invoices", "purchase_orders", "suppliers",
    },
    "How long do parcels take to arrive?": {"shipments"},
    "Which vans cost the most to fix?": {"vehicle_repairs", "delivery_vehicles"},
    "Which items are sent back most often?": {
        "sales_returns", "sales_order_lines", "products",
    },
    "Show the revenue of each shop": {"sales_orders", "stores"},
    "Which advert got the most clicks?": {"ad_clicks", "campaigns"},
    "How happy are people with our support?": {"satisfaction_surveys"},
    "Which meeting room is booked the most?": {"room_bookings", "meeting_rooms"},
    "When do our software licenses expire?": {"software_licenses"},
    "How many people applied for each job?": {"job_applicants", "job_openings"},
    "Which brands have the best star ratings?": {
        "customer_reviews", "products", "brands",
    },
}

FINAL: dict[str, set[str]] = {
    "Which clients still owe us money?": {"customer_invoices"},
    "What are our ten best selling products?": {"sales_order_lines", "products"},
    "How many hours did each worker put in last month?": {"attendance", "employees"},
    "Who finished the safety course?": {
        "training_enrollments", "training_courses", "employees",
    },
    "Which warehouse is almost full?": {"stock_levels", "warehouses"},
    "How much did staff claim back for travel?": {"expense_claims"},
    "Did any department spend more than planned?": {"budgets", "departments"},
    "Which delivery company is the slowest?": {"shipments", "carriers"},
    "How often did our computer systems go down?": {"system_outages"},
    "Which pages do visitors spend the most time on?": {"website_visits"},
    "Who tried to sign in but failed?": {"login_events", "employees"},
    "Which staff member solves the most customer problems?": {
        "support_tickets", "employees",
    },
    "How did the price of each product change over time?": {
        "product_prices", "products",
    },
    "Which members have the most reward points?": {"loyalty_accounts", "customers"},
    "How many emails from each campaign were opened?": {"email_sends", "campaigns"},
}
