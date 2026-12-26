import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "orders.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_name TEXT NOT NULL,
            item TEXT NOT NULL,
            amount_inr REAL NOT NULL,
            status TEXT NOT NULL,
            days_since_delivery INTEGER NOT NULL,
            refund_eligible INTEGER NOT NULL
        )
        """
    )

    sample_orders = [
        ("ORD-101", "Aarav", "Wireless Headphones", 2499.0, "delivered", 3, 1),
        ("ORD-102", "Priya", "Running Shoes", 3999.0, "delivered", 25, 0),
        ("ORD-103", "Rohan", "Smartwatch", 5499.0, "damaged_in_transit", 1, 1),
        ("ORD-104", "Neha", "Backpack", 1299.0, "refunded", 10, 0),
    ]

    cur.executemany(
        """
        INSERT OR IGNORE INTO orders
        (order_id, customer_name, item, amount_inr, status, days_since_delivery, refund_eligible)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        sample_orders,
    )
    conn.commit()
    conn.close()


def get_order(order_id: str) -> dict:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM orders WHERE order_id = ?", (order_id.upper(),))
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"error": f"Order {order_id} not found."}
    return dict(row)


def process_refund(order_id: str, reason: str) -> dict:
    order = get_order(order_id)
    if "error" in order:
        return order

    if order["status"] == "refunded":
        return {"order_id": order_id, "result": "already_refunded"}

    if not order["refund_eligible"]:
        return {
            "order_id": order_id,
            "result": "denied",
            "reason": "Order is outside the return window or ineligible for refund.",
        }

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "UPDATE orders SET status = 'refunded', refund_eligible = 0 WHERE order_id = ?",
        (order_id.upper(),),
    )
    conn.commit()
    conn.close()

    return {
        "order_id": order_id,
        "result": "approved",
        "refund_amount_inr": order["amount_inr"],
        "reason": reason,
    }