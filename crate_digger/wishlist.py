"""Albums to watch, a price to aim for, and the prices seen over time."""

from __future__ import annotations

import json
import sqlite3
import time


def save(conn: sqlite3.Connection, album_id: int, target: float | None = None) -> None:
    if target is not None and not 0 < target < 100_000:
        raise ValueError("The target price must be above zero")
    if not conn.execute("SELECT 1 FROM albums WHERE id = ?", (album_id,)).fetchone():
        raise ValueError("No such album")
    conn.execute(
        "INSERT INTO wishlist VALUES (?, ?, ?) "
        "ON CONFLICT (album_id) DO UPDATE SET target = excluded.target",
        (album_id, target, time.time()))
    conn.commit()


def remove(conn: sqlite3.Connection, album_id: int) -> None:
    conn.execute("DELETE FROM wishlist WHERE album_id = ?", (album_id,))
    conn.commit()


def items(conn: sqlite3.Connection) -> list[dict]:
    """Wishlist entries, those at or under their target first."""
    found = []
    for row in conn.execute(
        """
        SELECT w.album_id, w.target, a.artist, a.title, a.mbid, p.lowest, p.currency,
               p.release_id, p.pressings, p.is_sample, p.fetched_at
        FROM wishlist w JOIN albums a ON a.id = w.album_id
        LEFT JOIN prices p ON p.album_id = w.album_id
        ORDER BY w.added_at
        """
    ):
        item = dict(row)
        estimates = [p["suggested"]["vg_plus"] for p in json.loads(item.pop("pressings") or "[]")
                     if (p.get("suggested") or {}).get("vg_plus")]
        history = [dict(h) for h in conn.execute(
            "SELECT checked_at, lowest, vg_plus FROM price_history "
            "WHERE album_id = ? ORDER BY checked_at", (row["album_id"],))]
        seen = [h["lowest"] for h in history if h["lowest"] is not None]
        item |= {
            "vg_plus": min(estimates, default=None),
            "history": history,
            "change": round(seen[-1] - seen[0], 2) if len(seen) > 1 else None,
            "reached": bool(item["target"] and item["lowest"] is not None
                            and item["lowest"] <= item["target"]),
        }
        found.append(item)
    found.sort(key=lambda i: not i["reached"])
    return found
