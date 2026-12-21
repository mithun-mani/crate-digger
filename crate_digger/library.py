"""What the owner already has or does not want to see."""

from __future__ import annotations

import csv
import re
import sqlite3
from pathlib import Path

from .normalize import key

MARKS = ("owned", "hidden")


def set_mark(conn: sqlite3.Connection, album_id: int, mark: str, on: bool = True) -> None:
    if mark not in MARKS:
        raise ValueError(f"mark must be one of {', '.join(MARKS)}")
    row = conn.execute("SELECT artist_key, title_key FROM albums WHERE id = ?",
                       (album_id,)).fetchone()
    if row is None:
        raise ValueError("No such album")
    if on:
        conn.execute("INSERT OR IGNORE INTO marks (artist_key, title_key, mark) VALUES (?, ?, ?)",
                     (row["artist_key"], row["title_key"], mark))
    else:
        conn.execute("DELETE FROM marks WHERE artist_key = ? AND title_key = ? AND mark = ?",
                     (row["artist_key"], row["title_key"], mark))
    conn.commit()


def import_discogs_csv(conn: sqlite3.Connection, path: str | Path) -> int:
    """Mark everything in a Discogs collection export as owned."""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"Artist", "Title"} <= set(reader.fieldnames or []):
            raise ValueError("Expected a Discogs collection export with Artist and Title columns")
        rows = list(reader)
    conn.execute("DELETE FROM marks WHERE source = 'discogs'")
    for row in rows:
        # Discogs adds "(2)" or "*" to tell artists with the same name apart.
        artist = re.sub(r"(\s\(\d+\)|\*)+$", "", row["Artist"].strip())
        conn.execute("INSERT OR IGNORE INTO marks VALUES (?, ?, 'owned', 'discogs')",
                     (key(artist), key(row["Title"])))
    conn.commit()
    return len(rows)
