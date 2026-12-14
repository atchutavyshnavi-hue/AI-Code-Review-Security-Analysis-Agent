"""Inventory helpers written to follow secure coding practice (used to check for false alarms)."""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass

log = logging.getLogger(__name__)

DB_PATH = os.environ.get("INVENTORY_DB", "inventory.db")


@dataclass
class Item:
    sku: str
    name: str
    quantity: int


def get_item(sku: str) -> Item | None:
    """Return the item with this SKU, or None if it does not exist."""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        row = conn.execute(
            "SELECT sku, name, quantity FROM items WHERE sku = ?", (sku,)
        ).fetchone()
    return Item(*row) if row else None


def adjust_quantity(sku: str, change: int) -> int:
    """Add change to the stock level and return the new quantity."""
    if not isinstance(change, int):
        raise TypeError("change must be an integer")
    try:
        with closing(sqlite3.connect(DB_PATH)) as conn, conn:
            conn.execute("UPDATE items SET quantity = quantity + ? WHERE sku = ?", (change, sku))
            (quantity,) = conn.execute("SELECT quantity FROM items WHERE sku = ?", (sku,)).fetchone()
    except sqlite3.Error:
        log.exception("Could not update stock for %s", sku)
        raise
    return quantity
