"""A small shop, standing in for your order system and payment provider."""

import sqlite3
from contextlib import closing
from pathlib import Path

DATABASE = Path(__file__).with_name("shop.db")

ORDERS = [
    ("A-1001", "maya@example.com", "Ceramic lamp", 6400, "delivered, reported broken"),
    ("A-1002", "liam@example.com", "Desk chair", 18900, "delivered"),
    ("A-1003", "noor@example.com", "Wool blanket", 8200, "lost in transit"),
]


class RefundDeclined(Exception):  # noqa: N818 - reads better where it is raised
    """The payment provider said no, and no money moved."""


def _connect() -> sqlite3.Connection:
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE IF NOT EXISTS orders"
        " (id TEXT PRIMARY KEY, email TEXT, item TEXT, paid_cents INTEGER, delivery TEXT)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS refunds"
        " (idempotency_key TEXT PRIMARY KEY, order_id TEXT, cents INTEGER)"
    )
    db.executemany("INSERT OR IGNORE INTO orders VALUES (?, ?, ?, ?, ?)", ORDERS)
    db.commit()
    return db


def find_order(order_id: str) -> dict[str, object] | None:
    with closing(_connect()) as db:
        order = db.execute("SELECT * FROM orders WHERE id = ?", [order_id]).fetchone()
        if order is None:
            return None
        return {**order, "refunded_cents": _refunded(db, order_id)}


def refund(order_id: str, cents: int, *, idempotency_key: str) -> None:
    """Pay money back. The same key never pays twice, as with real providers."""
    with closing(_connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM refunds WHERE idempotency_key = ?", [idempotency_key]
        ).fetchone():
            return
        order = db.execute("SELECT paid_cents FROM orders WHERE id = ?", [order_id]).fetchone()
        if order is None:
            raise RefundDeclined("there is no such order")
        if _refunded(db, order_id) + cents > order["paid_cents"]:
            raise RefundDeclined("this is more than the customer paid")
        db.execute("INSERT INTO refunds VALUES (?, ?, ?)", [idempotency_key, order_id, cents])
        db.commit()


def _refunded(db: sqlite3.Connection, order_id: str) -> int:
    query = "SELECT coalesce(sum(cents), 0) FROM refunds WHERE order_id = ?"
    return int(db.execute(query, [order_id]).fetchone()[0])
