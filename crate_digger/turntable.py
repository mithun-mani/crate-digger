"""A log of records played, which feeds back into the picks.

Playing a record does not mark it as owned. Ownership comes from Discogs.
"""

from __future__ import annotations

import sqlite3
import time

# Both sides of a record, and pauses between them, count as one play.
SAME_PLAY_SECONDS = 2 * 3600


def log_spin(conn: sqlite3.Connection, album_id: int, now: float | None = None) -> bool:
    """Record a play. False if it was already logged."""
    now = time.time() if now is None else now
    if not conn.execute("SELECT 1 FROM albums WHERE id = ?", (album_id,)).fetchone():
        raise ValueError("No such album")
    recent = conn.execute(
        "SELECT 1 FROM spins WHERE album_id = ? AND played_at > ?",
        (album_id, now - SAME_PLAY_SECONDS)).fetchone()
    if recent:
        return False
    conn.execute("INSERT INTO spins VALUES (?, ?)", (album_id, now))
    conn.commit()
    return True


def recent_spins(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    return [dict(row) for row in conn.execute(
        """
        SELECT a.id AS album_id, a.artist, a.title, a.mbid, MAX(s.played_at) AS last_played,
               COUNT(*) AS plays
        FROM spins s JOIN albums a ON a.id = s.album_id
        GROUP BY a.id ORDER BY last_played DESC LIMIT ?
        """, (limit,))]
