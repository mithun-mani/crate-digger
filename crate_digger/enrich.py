"""Fill in album metadata, then vinyl prices."""

from __future__ import annotations

import json
import sqlite3
import time

from .scoring import album_stats
from .sources.discogs import PRICE_MAX_AGE
from .sources.http import FailureGuard


def _priority(conn: sqlite3.Connection) -> list[int]:
    """Albums worth spending API calls on: wishlist first, then best."""
    wished = [row[0] for row in conn.execute("SELECT album_id FROM wishlist")]
    history = [s.album_id for s in album_stats(conn)]
    found = [row[0] for row in conn.execute(
        "SELECT album_id FROM candidates ORDER BY similarity DESC, popularity_rank")]
    # Alternate so that discoveries get metadata even with a small limit.
    mixed = []
    for i in range(max(len(history), len(found))):
        mixed += history[i * 3:i * 3 + 3] + found[i:i + 1]
    return list(dict.fromkeys(wished + mixed))


def save_tracklist(conn: sqlite3.Connection, album_id: int, tracks: list) -> None:
    conn.execute("DELETE FROM tracklists WHERE album_id = ?", (album_id,))
    conn.executemany("INSERT INTO tracklists VALUES (?, ?, ?, ?)",
                     [(album_id, i, title, seconds) for i, (title, seconds) in enumerate(tracks, 1)])
    conn.execute("UPDATE albums SET track_count = ? WHERE id = ?", (len(tracks) or None, album_id))


def enrich(conn: sqlite3.Connection, mb, limit: int = 100,
           progress=lambda message: None) -> int:
    """Year, genres, rating and tracklist from MusicBrainz."""
    done = 0
    guard = FailureGuard(progress)
    for album_id in _priority(conn):
        if done >= limit:
            break
        album = conn.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
        if album["enriched_at"] or not album["mbid"]:
            continue
        progress(f"Details for {album['artist']}: {album['title']}")
        with guard.item():
            details = mb.album_details(album["mbid"])
            tracks = mb.tracklist(album["mbid"])
            conn.execute(
                "UPDATE albums SET year = COALESCE(?, year), genres = ?, rating = ?, "
                "rating_votes = ?, artist_mbid = COALESCE(?, artist_mbid), enriched_at = ? "
                "WHERE id = ?",
                (details["year"], json.dumps(details["genres"]), details["rating"],
                 details["rating_votes"], details["artist_mbid"], time.time(), album_id),
            )
            save_tracklist(conn, album_id, tracks)
            conn.commit()
            done += 1
    return done


def update_prices(conn: sqlite3.Connection, discogs, limit: int = 50,
                  progress=lambda message: None, only: list[int] | None = None) -> int:
    """Fetch Discogs prices that are missing or out of date."""
    done = 0
    guard = FailureGuard(progress)
    for album_id in _priority(conn) if only is None else only:
        if done >= limit:
            break
        fresh = conn.execute(
            "SELECT 1 FROM prices WHERE album_id = ? AND is_sample = 0 AND fetched_at > ?",
            (album_id, time.time() - PRICE_MAX_AGE)).fetchone()
        if fresh:
            continue
        album = conn.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
        progress(f"Price for {album['artist']}: {album['title']}")
        with guard.item():
            offer = discogs.album_offer(album["artist"], album["title"], album["year"])
            conn.execute(
                "INSERT OR REPLACE INTO prices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                (album_id, offer["lowest"], discogs.currency, offer["release_id"],
                 offer["num_for_sale"], json.dumps(offer["pressings"]),
                 offer["latest_pressing_year"], offer["rating"], offer["rating_votes"],
                 time.time()),
            )
            estimates = [p["suggested"]["vg_plus"] for p in offer["pressings"]
                         if p.get("suggested", {}).get("vg_plus")]
            conn.execute(
                "INSERT INTO price_history VALUES (?, ?, ?, ?, ?)",
                (album_id, time.time(), offer["lowest"], min(estimates, default=None),
                 discogs.currency))
            conn.commit()
            done += 1
    return done
