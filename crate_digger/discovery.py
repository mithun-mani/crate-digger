"""Find albums worth suggesting that the history does not already cover."""

from __future__ import annotations

import sqlite3

from .db import upsert_album
from .normalize import key
from .sources.http import FailureGuard
from .sources.musicbrainz import is_album
from .scoring import album_stats


def top_artists(conn: sqlite3.Connection, limit: int) -> list[tuple[str, str | None]]:
    """(name, MusicBrainz artist id) for the artists with the most listening."""
    weight: dict[str, list] = {}
    for stats in album_stats(conn):
        row = conn.execute("SELECT artist, artist_key, artist_mbid FROM albums WHERE id = ?",
                           (stats.album_id,)).fetchone()
        entry = weight.setdefault(row["artist_key"], [0.0, row["artist"], None])
        entry[0] += stats.weighted_plays
        entry[2] = entry[2] or row["artist_mbid"]
    ordered = sorted(weight.values(), key=lambda e: -e[0])[:limit]
    return [(name, mbid) for _, name, mbid in ordered]


def _add(conn, album_id: int, source: str, similarity: float, rank: int) -> None:
    conn.execute(
        "INSERT INTO candidates VALUES (?, ?, ?, ?) ON CONFLICT (album_id) DO UPDATE SET "
        "source_artist = excluded.source_artist, similarity = excluded.similarity, "
        "popularity_rank = excluded.popularity_rank WHERE excluded.similarity > similarity",
        (album_id, source, similarity, rank),
    )


def discover(conn: sqlite3.Connection, mb, listenbrainz=None, artists: int = 20,
             progress=lambda message: None) -> int:
    favorites = top_artists(conn, artists)
    known = {row[0] for row in conn.execute("SELECT DISTINCT artist_key FROM plays")}
    before = conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]
    guard = FailureGuard(progress)
    for name, artist_mbid in favorites:
        progress(f"Looking around {name}")
        with guard.item():
            _around(conn, mb, listenbrainz, name, artist_mbid, known)
        conn.commit()
    return conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] - before


def _around(conn, mb, listenbrainz, name: str, artist_mbid: str | None, known: set) -> None:
    # Other studio albums by a favorite artist.
    if artist_mbid:
        for rank, group in enumerate(mb.artist_albums(artist_mbid)[:6], 1):
            album_id = upsert_album(conn, name, group["title"], mbid=group["mbid"],
                                    artist_mbid=artist_mbid, year=group["year"])
            _add(conn, album_id, name, 1.0, rank)
    if not (listenbrainz and artist_mbid):
        return
    # Albums by similar artists the owner has not played.
    for similar, similar_mbid, match in listenbrainz.similar_artists(artist_mbid):
        if key(similar) in known:
            continue
        kept = 0
        for title in listenbrainz.top_albums(similar_mbid):
            group = mb.find_release_group(similar, title)
            if not group or not is_album(group) or group["secondary"]:
                continue
            kept += 1
            album_id = upsert_album(conn, similar, group["title"], mbid=group["mbid"],
                                    artist_mbid=group["artist_mbid"], year=group["year"])
            _add(conn, album_id, name, min(match, 0.99), kept)
            if kept == 2:
                break
