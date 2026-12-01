"""Sample e-commerce SQLite database to try the agent on.

    python -m sql_agent.sample_db            # writes data/business.db
    python -m sql_agent.sample_db other.db   # custom path
"""

from __future__ import annotations

import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

from .config import Settings, default_database_path

SCHEMA = """
CREATE TABLE customers (
    customer_id   INTEGER PRIMARY KEY,
    first_name    TEXT NOT NULL,
    last_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    city          TEXT NOT NULL,
    country       TEXT NOT NULL,
    segment       TEXT NOT NULL,          -- consumer | small_business | enterprise
    signup_date   TEXT NOT NULL           -- YYYY-MM-DD
);
CREATE TABLE products (
    product_id    INTEGER PRIMARY KEY,
    product_name  TEXT NOT NULL,
    category      TEXT NOT NULL,
    unit_price    REAL NOT NULL,
    unit_cost     REAL NOT NULL
);
CREATE TABLE orders (
    order_id      INTEGER PRIMARY KEY,
    customer_id   INTEGER NOT NULL REFERENCES customers(customer_id),
    order_date    TEXT NOT NULL,          -- YYYY-MM-DD
    status        TEXT NOT NULL,          -- completed | shipped | cancelled | refunded
    channel       TEXT NOT NULL           -- web | mobile | store
);
CREATE TABLE order_items (
    order_item_id INTEGER PRIMARY KEY,
    order_id      INTEGER NOT NULL REFERENCES orders(order_id),
    product_id    INTEGER NOT NULL REFERENCES products(product_id),
    quantity      INTEGER NOT NULL,
    unit_price    REAL NOT NULL,          -- price charged at time of sale
    discount      REAL NOT NULL DEFAULT 0 -- fraction, e.g. 0.10 = 10% off
);
"""

FIRST = ["Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Meera", "Arjun", "Kavya", "James", "Emma",
         "Liam", "Olivia", "Noah", "Sophia", "Lucas", "Mia", "Hannah", "Felix", "Chloe", "Ethan"]
LAST = ["Sharma", "Iyer", "Reddy", "Patel", "Nair", "Smith", "Johnson", "Brown", "Wilson", "Taylor",
        "Muller", "Schmidt", "Tan", "Lim", "Martin", "Clarke", "Kumar", "Singh", "Lee", "Walker"]
PLACES = {
    "India": ["Chennai", "Bengaluru", "Mumbai", "Hyderabad", "Delhi"],
    "United States": ["New York", "Austin", "Seattle", "Chicago"],
    "United Kingdom": ["London", "Manchester", "Leeds"],
    "Germany": ["Berlin", "Munich", "Hamburg"],
    "Singapore": ["Singapore"],
    "Australia": ["Sydney", "Melbourne"],
    "Canada": ["Toronto", "Vancouver"],
}
PRODUCTS = {
    "Electronics": [("Wireless Earbuds", 59.0), ("Smartwatch", 199.0), ("Bluetooth Speaker", 79.0),
                    ("USB-C Hub", 39.0), ("Noise-Cancelling Headphones", 249.0), ("4K Webcam", 129.0)],
    "Home & Kitchen": [("Air Fryer", 119.0), ("Coffee Grinder", 45.0), ("Chef Knife Set", 89.0),
                       ("Ceramic Cookware Set", 159.0), ("Water Purifier", 210.0)],
    "Books": [("Data Science Handbook", 42.0), ("SQL for Analysts", 35.0), ("Atomic Habits", 18.0),
              ("The Lean Startup", 20.0), ("Designing Data Apps", 48.0)],
    "Sports": [("Yoga Mat", 25.0), ("Adjustable Dumbbells", 179.0), ("Running Shoes", 95.0),
               ("Cricket Bat", 140.0), ("Fitness Tracker Band", 49.0)],
    "Beauty": [("Vitamin C Serum", 28.0), ("Hair Dryer", 65.0), ("Sunscreen SPF 50", 15.0),
               ("Electric Trimmer", 55.0)],
}
MARGIN = {"Electronics": 0.35, "Home & Kitchen": 0.42, "Books": 0.55, "Sports": 0.45, "Beauty": 0.62}


def create_sample_db(path: str | Path | None = None, seed: int = 42) -> Path:
    path = Path(path) if path else default_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    rng = random.Random(seed)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)

    customers = []
    for cid in range(1, 301):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        country = rng.choices(list(PLACES), weights=[35, 20, 12, 10, 8, 8, 7])[0]
        signup = date(2023, 1, 1) + timedelta(days=rng.randint(0, 900))
        segment = rng.choices(["consumer", "small_business", "enterprise"], weights=[70, 22, 8])[0]
        customers.append((cid, first, last, f"{first.lower()}.{last.lower()}{cid}@example.com",
                          rng.choice(PLACES[country]), country, segment, signup.isoformat()))
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?,?,?)", customers)

    products, pid = [], 0
    for category, items in PRODUCTS.items():
        for name, price in items:
            pid += 1
            products.append((pid, name, category, price, round(price * (1 - MARGIN[category]), 2)))
    conn.executemany("INSERT INTO products VALUES (?,?,?,?,?)", products)

    orders, items, item_id = [], [], 0
    start = date(2024, 1, 1)
    for oid in range(1, 2501):
        cust = rng.choice(customers)
        signup = date.fromisoformat(cust[7])
        first_day = max(start, signup)
        day = first_day + timedelta(days=rng.randint(0, (date(2025, 12, 31) - first_day).days))
        status = rng.choices(["completed", "shipped", "cancelled", "refunded"], weights=[78, 10, 8, 4])[0]
        channel = rng.choices(["web", "mobile", "store"], weights=[50, 35, 15])[0]
        orders.append((oid, cust[0], day.isoformat(), status, channel))
        heavy = 3 if cust[6] == "enterprise" else 1
        for product in rng.sample(products, rng.randint(1, 4)):
            item_id += 1
            qty = rng.randint(1, 3) * heavy
            discount = rng.choice([0, 0, 0, 0.05, 0.1, 0.15])
            items.append((item_id, oid, product[0], qty, product[3], discount))
    conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", orders)
    conn.executemany("INSERT INTO order_items VALUES (?,?,?,?,?,?)", items)
    conn.commit()
    conn.close()
    return path


def ensure_sample_db(settings: Settings) -> bool:
    """Create the sample database if the settings point at it and it is missing."""
    if settings.uses_sample_database and not default_database_path().exists():
        create_sample_db()
        return True
    return False


if __name__ == "__main__":
    out = create_sample_db(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"Sample database written to {out}")
