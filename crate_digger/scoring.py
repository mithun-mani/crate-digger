"""Score albums from listening behavior."""

from __future__ import annotations

import math
import sqlite3
from dataclasses import asdict, dataclass

from .matching import COUNTED

HALF_LIFE_DAYS = 365.0
SESSION_GAP_SECONDS = 300.0
WEIGHTS = {"volume": 0.40, "completion": 0.20, "breadth": 0.20, "front_to_back": 0.20}


@dataclass
class AlbumStats:
    album_id: int
    plays: int = 0
    finished: int = 0
    tracks_heard: int = 0
    track_count: int | None = None
    front_to_back: int = 0
    weighted_plays: float = 0.0
    last_played: float = 0.0
    days_since_played: int = 0
    most_played_track: str = ""
    most_played_count: int = 0
    score: float = 0.0

    def signals(self) -> dict:
        return asdict(self)


def _front_to_back_needed(track_count: int | None) -> int:
    return max(4, math.ceil(0.7 * track_count)) if track_count else 6


def album_stats(conn: sqlite3.Connection) -> list[AlbumStats]:
    """Statistics and a 0 to 100 score for every album in the history."""
    rows = conn.execute(
        f"""
        SELECT m.album_id, a.track_count, p.track, p.track_key, p.started_at, p.ended_at,
               p.reason_end, p.shuffle
        FROM plays p
        JOIN track_matches m USING (artist_key, album_key, track_key)
        LEFT JOIN albums a ON a.id = m.album_id
        ORDER BY p.started_at
        """
    ).fetchall()
    if not rows:
        return []
    # Recency is measured from the newest play, so old exports score sensibly.
    now = max(row["ended_at"] for row in rows)

    stats: dict[int, AlbumStats] = {}
    track_plays: dict[int, dict[str, list]] = {}
    run: set[str] = set()
    run_album: int | None = None
    previous_end = 0.0

    def close_run():
        if run_album is not None:
            album = stats[run_album]
            if len(run) >= _front_to_back_needed(album.track_count):
                album.front_to_back += 1
        run.clear()

    for row in rows:
        album_id = row["album_id"]
        finished = row["reason_end"] == "trackdone"
        in_order = finished and not row["shuffle"] and album_id is not None
        if not in_order or album_id != run_album \
                or row["started_at"] - previous_end > SESSION_GAP_SECONDS \
                or row["track_key"] in run:
            close_run()
            run_album = None
        previous_end = row["ended_at"]
        if album_id is None:  # in review or ignored
            continue

        album = stats.setdefault(album_id, AlbumStats(album_id, track_count=row["track_count"]))
        album.plays += 1
        album.finished += finished
        album.weighted_plays += 0.5 ** ((now - row["ended_at"]) / 86_400 / HALF_LIFE_DAYS)
        album.last_played = max(album.last_played, row["ended_at"])
        entry = track_plays.setdefault(album_id, {}).setdefault(row["track_key"], [0, row["track"]])
        entry[0] += 1
        if in_order:
            run_album = album_id
            run.add(row["track_key"])
    close_run()

    # "A lot of listening" is relative to this listener's own favorites.
    ordered = sorted(a.weighted_plays for a in stats.values())
    ceiling = max(ordered[int(0.95 * (len(ordered) - 1))], 10.0)
    for album in stats.values():
        tracks = track_plays[album.album_id]
        album.tracks_heard = len(tracks)
        album.most_played_count, album.most_played_track = max(tracks.values())
        album.days_since_played = int((now - album.last_played) // 86_400)
        parts = {
            "volume": min(1.0, math.log1p(album.weighted_plays) / math.log1p(ceiling)),
            # Shrink toward a half so two finished plays do not look perfect.
            "completion": (album.finished + 2) / (album.plays + 4),
            "breadth": min(1.0, album.tracks_heard / min(album.track_count or 8, 8)),
            "front_to_back": min(1.0, album.front_to_back / 3),
        }
        album.score = round(100 * sum(WEIGHTS[name] * value for name, value in parts.items()), 1)
    return sorted(stats.values(), key=lambda a: -a.score)


def is_likely_single(conn: sqlite3.Connection, album_id: int) -> bool:
    """An unconfirmed release where only the title track was ever played."""
    row = conn.execute(
        f"""
        SELECT a.mbid, a.title_key, COUNT(DISTINCT m.track_key) AS tracks,
               MIN(m.track_key) AS track_key, MAX(m.status = 'manual') AS manual
        FROM albums a JOIN track_matches m ON m.album_id = a.id
        WHERE a.id = ? AND m.status IN {COUNTED}
        """,
        (album_id,),
    ).fetchone()
    return (row["mbid"] is None and not row["manual"] and row["tracks"] == 1
            and row["track_key"] == row["title_key"])
