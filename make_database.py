"""Builds shop.db, two years of sales for a fictional Malaysian home and kitchen shop. Same seed, same data."""

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DB = Path(__file__).parent / "shop.db"

# name, category, price, cost, stock now, reorder when stock is at or below this
PRODUCTS = [
    ("Rice cooker 1.8L", "Appliances", 129.0, 84.0, 14, 10), ("Blender", "Appliances", 99.0, 62.0, 6, 10),
    ("Electric kettle", "Appliances", 59.0, 35.0, 31, 15), ("Air fryer", "Appliances", 259.0, 178.0, 4, 8),
    ("Non-stick pan", "Cookware", 49.0, 26.0, 40, 20), ("Wok 32cm", "Cookware", 69.0, 38.0, 18, 12),
    ("Stock pot", "Cookware", 89.0, 51.0, 9, 10), ("Knife set", "Cookware", 75.0, 40.0, 22, 10),
    ("Dinner plates (6)", "Tableware", 65.0, 34.0, 27, 15), ("Glass set (6)", "Tableware", 39.0, 19.0, 12, 15),
    ("Coffee mug", "Tableware", 15.0, 6.0, 85, 30), ("Cutlery set", "Tableware", 45.0, 22.0, 33, 15),
    ("Storage box 20L", "Storage", 29.0, 14.0, 52, 25), ("Spice rack", "Storage", 35.0, 18.0, 11, 12),
    ("Lunch box", "Storage", 25.0, 11.0, 64, 25), ("Shoe rack", "Storage", 79.0, 47.0, 7, 6),
]
CITIES = ["Kuala Lumpur", "Petaling Jaya", "Shah Alam", "Penang", "Johor Bahru", "Ipoh"]
FIRST = ["Aina", "Farid", "Mei Ling", "Ravi", "Siti", "Daniel", "Nurul", "Wei Jie", "Priya", "Hafiz", "Grace", "Kumar"]
LAST = ["Demo", "Sample", "Example", "Test", "Trial"]
SCHEMA = """
CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, name TEXT COLLATE NOCASE, city TEXT COLLATE NOCASE, joined_on TEXT);
CREATE TABLE products (product_id INTEGER PRIMARY KEY, product TEXT COLLATE NOCASE, category TEXT COLLATE NOCASE, price REAL, cost REAL,
                       stock INTEGER, reorder_level INTEGER);
CREATE TABLE orders (order_id INTEGER PRIMARY KEY, order_date TEXT, customer_id INTEGER REFERENCES customers,
                     channel TEXT COLLATE NOCASE, status TEXT COLLATE NOCASE,
                     year TEXT AS (substr(order_date, 1, 4)), month TEXT AS (substr(order_date, 1, 7)));
CREATE TABLE order_items (order_id INTEGER REFERENCES orders, product_id INTEGER REFERENCES products,
                          quantity INTEGER, unit_price REAL, PRIMARY KEY (order_id, product_id));
CREATE VIEW sales AS
SELECT o.order_id, o.order_date, o.year, o.month, o.status, o.channel, c.customer_id, c.name AS customer, c.city, p.product, p.category, i.quantity,
       ROUND(i.quantity * i.unit_price, 2) AS revenue, ROUND(i.quantity * (i.unit_price - p.cost), 2) AS profit
FROM order_items i JOIN orders o USING (order_id) JOIN customers c USING (customer_id) JOIN products p USING (product_id)
WHERE o.status = 'completed';
"""


def build(path=DB):
    rnd = random.Random(2026)
    Path(path).unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    start, end = date(2025, 1, 1), date(2026, 11, 30)
    names = [f"{f} {l}" for l in LAST for f in FIRST]
    joined = {}
    for n, name in enumerate(names, 1):
        joined[n] = start + timedelta(days=rnd.randint(0, 600) if n > 15 else 0)
        db.execute("INSERT INTO customers VALUES (?,?,?,?)",
                   (n, name, rnd.choices(CITIES, [34, 20, 14, 12, 12, 8])[0], joined[n].isoformat()))
    for n, p in enumerate(PRODUCTS, 1):
        db.execute("INSERT INTO products VALUES (?,?,?,?,?,?,?)", (n, *p))
    weight = {n: rnd.uniform(0.3, 2.0) for n in joined}
    popular = [rnd.uniform(0.4, 2.0) for _ in PRODUCTS]
    order = 1000
    for d in range((end - start).days + 1):
        day = start + timedelta(days=d)
        busy = 1.6 if day.month in (11, 12) else 1.25 if day.month == 3 else 1.0
        for _ in range(int(rnd.random() * 3.2 * busy * (1 + d / 1500))):
            buyers = [n for n in joined if joined[n] <= day]
            order += 1
            db.execute("INSERT INTO orders (order_id, order_date, customer_id, channel, status) VALUES (?,?,?,?,?)", (
                order, day.isoformat(), rnd.choices(buyers, [weight[n] for n in buyers])[0],
                rnd.choices(["Shop", "Website", "Shopee"], [40, 25, 35])[0],
                rnd.choices(["completed", "cancelled", "returned"], [91, 6, 3])[0]))
            items = set(rnd.choices(range(len(PRODUCTS)), popular, k=rnd.choices([1, 2, 3], [60, 28, 12])[0]))
            for i in sorted(items):
                price = PRODUCTS[i][2] * (0.9 if day.month == 11 else 1)  # 10% off in November
                db.execute("INSERT INTO order_items VALUES (?,?,?,?)",
                           (order, i + 1, rnd.choices([1, 2, 3, 4], [70, 20, 6, 4])[0], round(price, 2)))
    db.commit()
    db.close()


if __name__ == "__main__":
    build()
    with sqlite3.connect(DB) as db:
        for t in ("customers", "products", "orders", "order_items", "sales"):
            print(t, db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
