"""Creates a small sample shop database (shop.db)."""
import random
import sqlite3
from datetime import date, timedelta


def create_sample_db(path):
    rng = random.Random(7)
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT, city TEXT);
    CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, price REAL);
    CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id),
                        order_date TEXT, status TEXT);
    CREATE TABLE order_items(id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id),
                             product_id INTEGER REFERENCES products(id), quantity INTEGER);
    """)
    names = ["Asha", "Bikash", "Chen", "Diana", "Emeka", "Farah", "Gita", "Hari", "Ines", "Jon"]
    cities = ["Kathmandu", "Pokhara", "Delhi", "London"]
    con.executemany("INSERT INTO customers VALUES(?,?,?)",
                    [(i, n, rng.choice(cities)) for i, n in enumerate(names, 1)])
    products = [("Laptop", "Electronics", 900), ("Phone", "Electronics", 500),
                ("Headphones", "Electronics", 60), ("Desk", "Furniture", 150),
                ("Chair", "Furniture", 80), ("Notebook", "Stationery", 3),
                ("Pen", "Stationery", 1)]
    con.executemany("INSERT INTO products VALUES(?,?,?,?)",
                    [(i, *p) for i, p in enumerate(products, 1)])
    for order_id in range(1, 61):
        day = date(2026, 1, 1) + timedelta(days=rng.randrange(330))
        status = rng.choice(["completed", "completed", "pending", "cancelled"])
        con.execute("INSERT INTO orders VALUES(?,?,?,?)",
                    (order_id, rng.randint(1, 10), day.isoformat(), status))
        for product_id in rng.sample(range(1, 8), rng.randint(1, 3)):
            con.execute("INSERT INTO order_items(order_id, product_id, quantity) VALUES(?,?,?)",
                        (order_id, product_id, rng.randint(1, 4)))
    con.commit()
    con.close()
