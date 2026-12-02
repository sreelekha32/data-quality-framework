import sqlite3

import pytest

from dqf import SqliteExecutor

ORDERS = [
    # order_id, customer_id, status, price, purchased_at, delivered_at
    ("o1", "c1", "delivered", 10.0, "2026-12-01 10:00:00", "2026-12-03 10:00:00"),
    ("o2", "c2", "delivered", 20.0, "2026-12-01 11:00:00", "2026-12-02 09:00:00"),
    ("o3", "c3", "shipped", -5.0, "2026-12-01 12:00:00", None),                 # negative price
    ("o4", None, "delivered", 15.0, "2026-12-01 13:00:00", "2026-12-02 13:00:00"),  # null customer
    ("o5", "c1", "weird", 30.0, "2026-12-01 14:00:00", None),                   # bad status
    ("o5", "c1", "weird", 30.0, "2026-12-01 14:00:00", None),                   # duplicate o5, bad status
    ("o6", "ghost", "delivered", 12.0, "2026-12-01 15:00:00", "2026-11-30 15:00:00"),  # orphan + delivered early
    ("o7", "c2", "delivered", 500.0, "2026-12-01 16:00:00", "2026-12-02 16:00:00"),    # price above max
]


@pytest.fixture
def executor():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE orders (order_id TEXT, customer_id TEXT, status TEXT, price REAL, "
                 "purchased_at TEXT, delivered_at TEXT)")
    conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?)", ORDERS)
    conn.execute("CREATE TABLE customers (customer_id TEXT)")
    conn.executemany("INSERT INTO customers VALUES (?)", [("c1",), ("c2",), ("c3",)])
    yield SqliteExecutor(conn)
    conn.close()
