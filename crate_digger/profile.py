"""What the owner has and what they have listened to, for the Profile page."""

from __future__ import annotations

import json
import sqlite3

OWNED = """EXISTS (SELECT 1 FROM marks k WHERE k.artist_key = a.artist_key
         AND k.title_key = a.title_key AND k.mark = 'owned')"""

# Listening per album, through the track matches made when the history was imported.
_LISTENING = f"""
    SELECT a.id AS album_id, a.artist, a.title, a.mbid, a.year, a.genres,
           COUNT(*) AS plays, SUM(p.ms_played) AS ms,
           COUNT(DISTINCT m.track_key) AS tracks_heard, a.track_count,
           MAX(p.started_at) AS last_played, MIN(p.started_at) AS first_played,
           {OWNED} AS owned
    FROM plays p
    JOIN track_matches m USING (artist_key, album_key, track_key)
    JOIN albums a ON a.id = m.album_id
    WHERE m.status NOT IN ('ignored', 'review')
    GROUP BY a.id
"""

SORTS = {
    "time": "ms DESC",
    "plays": "plays DESC",
    "recent": "last_played DESC",
    "oldest": "first_played ASC",
    "name": "artist COLLATE NOCASE, title COLLATE NOCASE",
}


def _album(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["genres"] = json.loads(item.get("genres") or "[]")
    if item.get("ms") is not None:
        item["minutes"] = round(item.pop("ms") / 60000)
    return item


def summary(conn: sqlite3.Connection) -> dict:
    """Headline numbers, plus the top artists and genres."""
    plays, ms, first, last = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(ms_played), 0), MIN(started_at), MAX(started_at) FROM plays"
    ).fetchone()
    owned = conn.execute(f"SELECT COUNT(*) FROM albums a WHERE {OWNED}").fetchone()[0]
    listened = list(conn.execute(_LISTENING))
    artists: dict[str, float] = {}
    genres: dict[str, float] = {}
    for row in listened:
        artists[row["artist"]] = artists.get(row["artist"], 0) + row["ms"]
        for genre in json.loads(row["genres"] or "[]"):
            genres[genre] = genres.get(genre, 0) + row["ms"]

    def top(totals, n):
        best = sorted(totals.items(), key=lambda kv: -kv[1])[:n]
        return [{"name": name, "minutes": round(value / 60000)} for name, value in best]

    return {
        "owned": owned,
        "plays": plays,
        "hours": round(ms / 3_600_000),
        "albums_heard": len(listened),
        "first_played": first,
        "last_played": last,
        "owned_heard": sum(1 for r in listened if r["owned"]),
        "top_artists": top(artists, 8),
        "top_genres": top(genres, 8),
        "has_history": plays > 0,
    }


def collection(conn: sqlite3.Connection, query: str = "") -> list[dict]:
    """Owned records, with how much each has been played."""
    heard = {r["album_id"]: _album(r) for r in conn.execute(_LISTENING)}
    items = []
    for row in conn.execute(
            f"""SELECT a.id AS album_id, a.artist, a.title, a.mbid, a.year, a.genres
                FROM albums a WHERE {OWNED}
                ORDER BY a.artist COLLATE NOCASE, a.year, a.title COLLATE NOCASE"""):
        item = _album(row)
        stats = heard.get(item["album_id"], {})
        item |= {"plays": stats.get("plays", 0), "minutes": stats.get("minutes", 0),
                 "last_played": stats.get("last_played")}
        items.append(item)
    return _filter(items, query)


def listening(conn: sqlite3.Connection, sort: str = "time", query: str = "",
              owned: str = "any", limit: int = 300) -> list[dict]:
    if sort not in SORTS:
        raise ValueError(f"Unknown sort: {sort}")
    rows = [_album(r) for r in conn.execute(f"SELECT * FROM ({_LISTENING}) ORDER BY {SORTS[sort]}")]
    if owned == "yes":
        rows = [r for r in rows if r["owned"]]
    elif owned == "no":
        rows = [r for r in rows if not r["owned"]]
    return _filter(rows, query)[:limit]


def tracks_played(conn: sqlite3.Connection, album_id: int) -> list[dict]:
    """Tracks of an album that were played, most played first."""
    return [dict(r) for r in conn.execute(
        """
        SELECT MIN(p.track) AS title, COUNT(*) AS plays, SUM(p.ms_played) / 60000 AS minutes
        FROM plays p JOIN track_matches m USING (artist_key, album_key, track_key)
        WHERE m.album_id = ? AND m.status NOT IN ('ignored', 'review')
        GROUP BY m.track_key ORDER BY plays DESC, title LIMIT 40
        """, (album_id,))]


def _filter(items: list[dict], query: str) -> list[dict]:
    words = query.lower().split()
    return [i for i in items
            if all(w in f"{i['artist']} {i['title']} {' '.join(i.get('genres', []))}".lower()
                   for w in words)]
