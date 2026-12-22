"""What the owner already has or does not want to see."""

from __future__ import annotations

import csv
import re
import sqlite3
from pathlib import Path

from .db import upsert_album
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


def _artist_name(name: str) -> str:
    # Discogs adds "(2)" or "*" to tell artists with the same name apart.
    return re.sub(r"(\s\(\d+\)|\*)+$", "", name.strip())


def mark_discogs_owned(conn: sqlite3.Connection, records: list[tuple[str, str]]) -> int:
    """Replace the owned marks that came from Discogs with this collection.

    Marks made by hand in the app are kept. Each record also becomes a known
    album, so it can be chosen as the record on the turntable.
    """
    conn.execute("DELETE FROM marks WHERE source = 'discogs'")
    for artist, title in records:
        artist = _artist_name(artist)
        upsert_album(conn, artist, title)
        conn.execute("INSERT OR IGNORE INTO marks VALUES (?, ?, 'owned', 'discogs')",
                     (key(artist), key(title)))
    conn.commit()
    return len(records)


def import_discogs_csv(conn: sqlite3.Connection, path: str | Path) -> int:
    """Mark everything in a Discogs collection export as owned."""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"Artist", "Title"} <= set(reader.fieldnames or []):
            raise ValueError("Expected a Discogs collection export with Artist and Title columns")
        rows = list(reader)
    return mark_discogs_owned(conn, [(row["Artist"], row["Title"]) for row in rows])
