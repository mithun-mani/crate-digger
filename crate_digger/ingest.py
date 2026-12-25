"""Load a Spotify Extended Streaming History folder into SQLite."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .normalize import key

MIN_MS_PLAYED = 30_000


def history_files(folder: str | Path) -> list[Path]:
    """Audio history files anywhere under the folder. Video files are ignored."""
    path = Path(str(folder).strip().strip("\"'")).expanduser()
    return sorted(path.rglob("Streaming_History_Audio*.json"))


def clean_play(raw: dict) -> tuple[dict | None, str]:
    """Return (row, "kept") or (None, reason).

    Only the fields named here are copied, so username, IP address, user agent
    and anything Spotify adds later never reach the database.
    """
    track = raw.get("master_metadata_track_name")
    artist = raw.get("master_metadata_album_artist_name")
    # Spotify's newer exports call the album field master_metadata_album_album_name.
    album = raw.get("master_metadata_album_album_name") or raw.get("master_metadata_album_name")
    if not (track and artist and album):
        return None, "podcast_or_no_metadata"
    ms_played = raw.get("ms_played") or 0
    if ms_played < MIN_MS_PLAYED:
        return None, "too_short"
    try:
        ended = datetime.fromisoformat(raw["ts"].replace("Z", "+00:00"))
    except (KeyError, ValueError, AttributeError):
        return None, "bad_timestamp"
    if ended.tzinfo is None:
        ended = ended.replace(tzinfo=timezone.utc)
    ended_at = ended.timestamp()
    return {
        "ts": raw["ts"],
        "started_at": ended_at - ms_played / 1000,
        "ended_at": ended_at,
        "ms_played": ms_played,
        "track": track,
        "artist": artist,
        "album": album,
        "track_key": key(track),
        "artist_key": key(artist),
        "album_key": key(album),
        "uri": raw.get("spotify_track_uri") or "",
        "reason_start": raw.get("reason_start"),
        "reason_end": raw.get("reason_end"),
        "shuffle": int(bool(raw.get("shuffle"))),
    }, "kept"


def ingest_folder(conn: sqlite3.Connection, folder: str | Path) -> Counter:
    """Import every audio history file. Safe to run again on the same data."""
    files = history_files(folder)
    if not files:
        raise FileNotFoundError(f"No Streaming_History_Audio*.json files under {folder}")
    stats: Counter = Counter(files=len(files))
    for path in files:
        with path.open(encoding="utf-8") as handle:
            plays = json.load(handle)
        for raw in plays:
            row, reason = clean_play(raw)
            if row is None:
                stats[reason] += 1
                continue
            cursor = conn.execute(
                f"INSERT OR IGNORE INTO plays ({', '.join(row)}) "
                f"VALUES ({', '.join(':' + name for name in row)})",
                row,
            )
            stats["kept" if cursor.rowcount else "duplicate"] += 1
    conn.commit()
    return stats
