"""A self-contained sample library so the app can be tried with no keys or data.

Prices, ratings and links between artists here are invented, and every price is
flagged as a sample.
"""

from __future__ import annotations

import json
import random
import sqlite3
import time
from pathlib import Path

from . import matching, ranking, synth
from .catalog import ALBUMS
from .db import upsert_album
from .enrich import save_tracklist
from .ingest import ingest_folder

# (artist, album, year, genre, favorite artist that "led" here)
_DISCOVERIES = [
    ("Radiohead", "Kid A", 2000, "alternative rock", "Radiohead"),
    ("Real Estate", "Days", 2011, "indie rock", "Mac DeMarco"),
    ("Bill Evans Trio", "Sunday at the Village Vanguard", 1961, "jazz", "Miles Davis"),
    ("Justice", "Cross", 2007, "electronic", "Daft Punk"),
    ("Foster the People", "Torches", 2011, "indie pop", "Two Door Cinema Club"),
]


def _add_price(conn: sqlite3.Connection, album_id: int, year: int) -> None:
    rng = random.Random(f"price|{album_id}")
    pressings = []
    for tags, when in ((["reissue", "180g"], rng.randrange(2016, 2027)), (["original"], year),
                       (["reissue", "colored"], rng.randrange(2018, 2027))):
        pressings.append({"release_id": None, "year": when, "format": "LP, Album (sample)",
                          "label": "Sample", "tags": tags,
                          "lowest": round(rng.uniform(14, 55), 2),
                          "num_for_sale": rng.randrange(1, 60)})
    conn.execute(
        "INSERT OR REPLACE INTO prices VALUES (?, ?, 'USD', NULL, ?, ?, ?, NULL, 0, 1, ?)",
        (album_id, min(p["lowest"] for p in pressings),
         sum(p["num_for_sale"] for p in pressings), json.dumps(pressings),
         max(p["year"] for p in pressings), time.time()),
    )


def build(conn: sqlite3.Connection, folder: str | Path) -> int:
    synth.write_history(folder)
    ingest_folder(conn, folder)
    matching.match_locally(conn)
    for entry in ALBUMS:
        album_id = upsert_album(conn, entry["artist"], entry["album"], year=entry["year"],
                                genres=json.dumps([entry["genre"]]))
        save_tracklist(conn, album_id, [(title, None) for title in entry["tracks"]])
        _add_price(conn, album_id, entry["year"])
    for artist, title, year, genre, source in _DISCOVERIES:
        album_id = upsert_album(conn, artist, title, year=year, genres=json.dumps([genre]))
        similarity = 1.0 if artist == source else 0.8
        conn.execute("INSERT OR REPLACE INTO candidates VALUES (?, ?, ?, 1)",
                     (album_id, source, similarity))
        _add_price(conn, album_id, year)
    conn.commit()
    return ranking.rebuild(conn)
