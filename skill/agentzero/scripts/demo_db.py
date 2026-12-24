#!/usr/bin/env python3
"""Make a small shop database to try AgentZero on: customers, products, orders, order_items.

    python demo_db.py            writes shop.sqlite in the current folder
    python demo_db.py PATH       writes it somewhere else

The data is made up and the same every time.
"""

from __future__ import annotations

import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

FIRST = ["Asha", "Ben", "Chen", "Dana", "Eli", "Fatima", "Gus", "Hana", "Ivan", "Jia", "Kofi",
         "Lena", "Mateo", "Nina", "Omar", "Priya", "Quinn", "Rosa", "Sam", "Tara"]
CITIES = ["Pune", "Delhi", "Mumbai", "Bengaluru", "Chennai"]
PRODUCTS = [("Notebook", "stationery", 60), ("Gel pen", "stationery", 25),
            ("Backpack", "bags", 1200), ("Laptop sleeve", "bags", 800),
            ("Water bottle", "kitchen", 350), ("Lunch box", "kitchen", 450),
            ("USB cable", "electronics", 199), ("Earphones", "electronics", 999),
            ("Desk lamp", "electronics", 1500), ("Sticky notes", "stationery", 40)]


def build(path: Path) -> Path:
    if path.exists():  # it may be the user's own database: never replace it
        raise FileExistsError(f"{path} already exists and was not touched. Choose another name.")
    rng = random.Random(7)
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, city TEXT,
            status TEXT NOT NULL, joined DATE);
        CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT,
            price INTEGER NOT NULL);
        CREATE TABLE orders (id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id), ordered DATE NOT NULL);
        CREATE TABLE order_items (order_id INTEGER NOT NULL REFERENCES orders(id),
            product_id INTEGER NOT NULL REFERENCES products(id), quantity INTEGER NOT NULL,
            PRIMARY KEY (order_id, product_id));
    """)
    start = date(2026, 1, 1)
    for i, name in enumerate(FIRST, 1):
        status = "A" if rng.random() < 0.8 else "X"  # A = active, X = closed account
        joined = start + timedelta(days=rng.randrange(0, 200))
        conn.execute("INSERT INTO customers VALUES (?,?,?,?,?)",
                     (i, name, rng.choice(CITIES), status, joined.isoformat()))
    conn.executemany("INSERT INTO products VALUES (?,?,?,?)",
                     [(i, *p) for i, p in enumerate(PRODUCTS, 1)])
    for order_id in range(1, 121):
        customer = rng.randint(1, len(FIRST))
        ordered = start + timedelta(days=rng.randrange(0, 350))
        conn.execute("INSERT INTO orders VALUES (?,?,?)", (order_id, customer, ordered.isoformat()))
        for product in rng.sample(range(1, len(PRODUCTS) + 1), rng.randint(1, 3)):
            conn.execute("INSERT INTO order_items VALUES (?,?,?)",
                         (order_id, product, rng.randint(1, 4)))
    conn.commit()
    conn.close()
    return path


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "shop.sqlite")
    try:
        print(f"made {build(target)}")
    except FileExistsError as err:
        print(f"error: {err}")
        sys.exit(1)
