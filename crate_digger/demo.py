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


# Real MusicBrainz release group ids, so the sample library shows cover art.
_COVER_IDS = {
    "Two Door Cinema Club|Tourist History": "a3597f45-b9d9-4c8a-803e-0a7d0d4d4e9b",
    "Radiohead|In Rainbows": "6e335887-60ba-38f0-95af-fae7774336bf",
    "Radiohead|OK Computer": "b1392450-e666-3926-a536-22c65f834433",
    "Fleetwood Mac|Rumours": "416bb5e5-c7d1-3977-8fd7-7c9daf6c2be6",
    "Daft Punk|Discovery": "48117b90-a16e-34ca-a514-19c702df1158",
    "Daft Punk|Random Access Memories": "aa997ea0-2936-40bd-884d-3af8a0e064dc",
    "Tame Impala|Currents": "08aa7a6c-3e43-4459-87b2-e47faf3a088a",
    "Frank Ocean|channel ORANGE": "f8f4167d-897c-4b25-a171-638374d1dfa4",
    "Kendrick Lamar|good kid, m.A.A.d city": "499c19c8-0dab-4824-884b-6191d145e95b",
    "The Strokes|Is This It": "efea26d1-a016-30f6-b8e2-bc8c02336b0a",
    "Arctic Monkeys|AM": "a348ba2f-f8b3-4686-b928-e63d8d94d543",
    "Phoenix|Wolfgang Amadeus Phoenix": "32304f6e-5b80-3818-a66b-47f09efff0d9",
    "Vampire Weekend|Vampire Weekend": "6719eb4c-42fb-3118-84a2-98c2fdbca79f",
    "MGMT|Oracular Spectacular": "f7da2770-bf72-3dea-8904-ff6135822724",
    "Amy Winehouse|Back to Black": "6eac2e57-ee50-36f8-b0c4-c4c847a2c098",
    "Miles Davis|Kind of Blue": "8e8a594f-2175-38c7-a871-abb68ec363e7",
    "The Beatles|Abbey Road": "9162580e-5df4-32de-80cc-f45a8d8a9b1d",
    "Mac DeMarco|Salad Days": "99c195d6-0247-48d0-83ab-640ecca7a74f",
    "Glass Animals|How to Be a Human Being": "122e15fb-266e-4b72-91e2-bb7737394365",
    "Radiohead|Kid A": "e75c0549-ad55-39e3-8025-c72c5d4a3c5d",
    "Real Estate|Days": "0f8b895a-668f-48a9-a0b3-7dff5a78678b",
    "Bill Evans Trio|Sunday at the Village Vanguard": "79a8fca9-2678-3c9c-a18f-b6f715d2375d",
    "Foster the People|Torches": "535748f7-5b3d-4a2a-8f9c-bd8baa587239",
}


def _add_price(conn: sqlite3.Connection, album_id: int, year: int) -> None:
    rng = random.Random(f"price|{album_id}")
    pressings = []
    for tags, when in ((["reissue", "180g"], rng.randrange(2016, 2027)), (["original"], year),
                       (["reissue", "colored"], rng.randrange(2018, 2027))):
        pressings.append({"release_id": None, "year": when, "format": "LP, Album (sample)",
                          "label": "Sample", "tags": tags,
                          "lowest": (lowest := round(rng.uniform(14, 55), 2)),
                          "suggested": {"vg_plus": round(lowest * rng.uniform(0.9, 1.7), 2),
                                        "near_mint": round(lowest * 1.9, 2)},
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
                                genres=json.dumps([entry["genre"]]),
                                mbid=_COVER_IDS.get(f"{entry['artist']}|{entry['album']}"))
        save_tracklist(conn, album_id, [(title, None) for title in entry["tracks"]])
        _add_price(conn, album_id, entry["year"])
    for artist, title, year, genre, source in _DISCOVERIES:
        album_id = upsert_album(conn, artist, title, year=year, genres=json.dumps([genre]),
                                mbid=_COVER_IDS.get(f"{artist}|{title}"))
        similarity = 1.0 if artist == source else 0.8
        conn.execute("INSERT OR REPLACE INTO candidates VALUES (?, ?, ?, 1)",
                     (album_id, source, similarity))
        _add_price(conn, album_id, year)
    conn.commit()
    return ranking.rebuild(conn)
