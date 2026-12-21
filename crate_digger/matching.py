"""Decide which canonical album every played track counts toward."""

from __future__ import annotations

import sqlite3

from .db import upsert_album
from .sources.http import FailureGuard
from .sources.musicbrainz import is_album

# Statuses whose plays count toward an album.
COUNTED = ("provisional", "matched", "manual")


def _set(conn, artist_key, album_key, track_key, album_id, status, note=None):
    conn.execute(
        "INSERT OR REPLACE INTO track_matches VALUES (?, ?, ?, ?, ?, ?)",
        (artist_key, album_key, track_key, album_id, status, note),
    )


def match_locally(conn: sqlite3.Connection) -> int:
    """Give every new play a provisional album without using the network.

    A track heard from a small release (a single, or a few songs of a
    compilation) is credited to a clearly bigger album by the same artist if the
    history shows it there. MusicBrainz matching later overrules these guesses.
    """
    homes: dict[tuple[str, str], tuple] = {}
    for row in conn.execute(
        """
        WITH sizes AS (
            SELECT artist_key, album_key, COUNT(DISTINCT track_key) AS size
            FROM plays GROUP BY artist_key, album_key
        )
        SELECT p.artist_key, p.track_key, p.album_key, p.artist, p.album, s.size
        FROM plays p JOIN sizes s USING (artist_key, album_key)
        WHERE s.size >= 3
        GROUP BY p.artist_key, p.track_key, p.album_key
        ORDER BY s.size
        """
    ):
        homes[(row["artist_key"], row["track_key"])] = tuple(row)

    new = conn.execute(
        """
        SELECT p.artist_key, p.album_key, p.track_key, MIN(p.artist) AS artist,
               MIN(p.album) AS album
        FROM plays p LEFT JOIN track_matches m USING (artist_key, album_key, track_key)
        WHERE m.track_key IS NULL
        GROUP BY p.artist_key, p.album_key, p.track_key
        """
    ).fetchall()
    for row in new:
        album = row["album"]
        home = homes.get((row["artist_key"], row["track_key"]))
        own_size = conn.execute(
            "SELECT COUNT(DISTINCT track_key) FROM plays WHERE artist_key = ? AND album_key = ?",
            (row["artist_key"], row["album_key"]),
        ).fetchone()[0]
        if home and home[2] != row["album_key"] and own_size <= 0.75 * home[5]:
            album = home[4]
        album_id = upsert_album(conn, row["artist"], album)
        _set(conn, row["artist_key"], row["album_key"], row["track_key"], album_id, "provisional")
    conn.commit()
    return len(new)


def _remember(conn, artist: str, group: dict) -> int:
    return upsert_album(conn, artist, group["title"], mbid=group["mbid"],
                        artist_mbid=group["artist_mbid"], year=group["year"])


def match_with_musicbrainz(conn: sqlite3.Connection, mb, limit: int | None = None,
                           progress=lambda message: None) -> dict:
    """Confirm provisional matches, most played releases first. Resumable."""
    sources = conn.execute(
        """
        SELECT p.artist_key, p.album_key, MIN(p.artist) AS artist, MIN(p.album) AS album,
               COUNT(*) AS plays
        FROM plays p JOIN track_matches m USING (artist_key, album_key, track_key)
        WHERE m.status = 'provisional'
        GROUP BY p.artist_key, p.album_key
        ORDER BY plays DESC LIMIT ?
        """,
        (-1 if limit is None else limit,),
    ).fetchall()
    totals = {"matched": 0, "review": 0, "ignored": 0}
    guard = FailureGuard(progress)
    for number, source in enumerate(sources, 1):
        progress(f"[{number}/{len(sources)}] {source['artist']}: {source['album']}")
        with guard.item():
            _match_release(conn, mb, source, totals)
        conn.commit()
    return totals


def _match_release(conn, mb, source, totals: dict) -> None:
    artist = source["artist"]
    group = mb.find_release_group(artist, source["album"])
    tracks = conn.execute(
        """
        SELECT p.track_key, MIN(p.track) AS track
        FROM plays p JOIN track_matches m USING (artist_key, album_key, track_key)
        WHERE p.artist_key = ? AND p.album_key = ? AND m.status = 'provisional'
        GROUP BY p.track_key
        """,
        (source["artist_key"], source["album_key"]),
    ).fetchall()
    for track in tracks:
        conn.commit()  # do not hold the write lock across network calls
        keys = (source["artist_key"], source["album_key"], track["track_key"])
        if group and is_album(group):
            _set(conn, *keys, _remember(conn, artist, group), "matched")
            totals["matched"] += 1
            continue
        parent = mb.find_parent_album(artist, track["track"])
        if parent:
            _set(conn, *keys, _remember(conn, artist, parent), "matched")
            totals["matched"] += 1
        elif group and group["primary"] in ("Single", "EP"):
            _set(conn, *keys, None, "ignored", "single or EP with no parent album")
            totals["ignored"] += 1
        else:
            _set(conn, *keys, None, "review", "no studio album found")
            totals["review"] += 1


def review_list(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT p.artist_key, p.album_key, MIN(p.artist) AS artist, MIN(p.album) AS album,
               COUNT(*) AS plays, COUNT(DISTINCT p.track_key) AS tracks,
               MIN(p.track) AS sample_track
        FROM plays p JOIN track_matches m USING (artist_key, album_key, track_key)
        WHERE m.status = 'review'
        GROUP BY p.artist_key, p.album_key
        ORDER BY plays DESC
        """
    )
    return [dict(row) for row in rows]


def resolve(conn: sqlite3.Connection, artist_key: str, album_key: str,
            album_title: str | None) -> None:
    """Owner's fix for a review item: name the album, or None to ignore it."""
    row = conn.execute(
        "SELECT artist FROM plays WHERE artist_key = ? AND album_key = ? LIMIT 1",
        (artist_key, album_key),
    ).fetchone()
    if row is None:
        raise ValueError("No such release in the history")
    album_id = upsert_album(conn, row["artist"], album_title) if album_title else None
    conn.execute(
        "UPDATE track_matches SET album_id = ?, status = ?, note = NULL "
        "WHERE artist_key = ? AND album_key = ? AND status = 'review'",
        (album_id, "manual" if album_title else "ignored", artist_key, album_key),
    )
    conn.commit()
