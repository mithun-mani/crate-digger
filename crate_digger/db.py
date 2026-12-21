"""SQLite schema and connection helper."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS plays (
    ts TEXT NOT NULL,              -- end of play, UTC
    started_at REAL NOT NULL,      -- unix seconds
    ended_at REAL NOT NULL,
    ms_played INTEGER NOT NULL,
    track TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT NOT NULL,           -- album the track was played from
    track_key TEXT NOT NULL,
    artist_key TEXT NOT NULL,
    album_key TEXT NOT NULL,
    uri TEXT NOT NULL,
    reason_start TEXT,
    reason_end TEXT,
    shuffle INTEGER NOT NULL DEFAULT 0,
    UNIQUE (ts, uri, ms_played)
);
CREATE INDEX IF NOT EXISTS plays_album ON plays (artist_key, album_key);

-- Canonical albums: those in the history and candidates that are new to the owner.
CREATE TABLE IF NOT EXISTS albums (
    id INTEGER PRIMARY KEY,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    artist_key TEXT NOT NULL,
    title_key TEXT NOT NULL,
    mbid TEXT,                     -- MusicBrainz release group
    artist_mbid TEXT,
    year INTEGER,
    genres TEXT NOT NULL DEFAULT '[]',
    rating REAL,                   -- community rating, 0 to 5
    rating_votes INTEGER NOT NULL DEFAULT 0,
    track_count INTEGER,
    enriched_at REAL,
    UNIQUE (artist_key, title_key)
);

-- Which canonical album each played (artist, source album, track) counts toward.
CREATE TABLE IF NOT EXISTS track_matches (
    artist_key TEXT NOT NULL,
    album_key TEXT NOT NULL,
    track_key TEXT NOT NULL,
    album_id INTEGER REFERENCES albums (id),
    status TEXT NOT NULL,          -- matched, review, ignored, manual
    note TEXT,
    PRIMARY KEY (artist_key, album_key, track_key)
);

CREATE TABLE IF NOT EXISTS candidates (
    album_id INTEGER PRIMARY KEY REFERENCES albums (id),
    source_artist TEXT NOT NULL,   -- artist in the history that led here
    similarity REAL NOT NULL,      -- 0 to 1, 1 means the same artist
    popularity_rank INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS prices (
    album_id INTEGER PRIMARY KEY REFERENCES albums (id),
    lowest REAL,
    currency TEXT,
    release_id INTEGER,            -- Discogs release the lowest price belongs to
    num_for_sale INTEGER,
    pressings TEXT NOT NULL DEFAULT '[]',
    latest_pressing_year INTEGER,
    rating REAL,
    rating_votes INTEGER NOT NULL DEFAULT 0,
    is_sample INTEGER NOT NULL DEFAULT 0,
    fetched_at REAL NOT NULL
);

-- Owner decisions, keyed by name so they survive rescoring and rematching.
CREATE TABLE IF NOT EXISTS marks (
    artist_key TEXT NOT NULL,
    title_key TEXT NOT NULL,
    mark TEXT NOT NULL,            -- owned or hidden
    source TEXT NOT NULL DEFAULT 'ui',
    PRIMARY KEY (artist_key, title_key, mark)
);

CREATE TABLE IF NOT EXISTS recommendations (
    album_id INTEGER PRIMARY KEY REFERENCES albums (id),
    kind TEXT NOT NULL,            -- history or discovery
    taste REAL NOT NULL,           -- 0 to 100
    rank_score REAL NOT NULL,
    signals TEXT NOT NULL,
    explanation TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS wishlist (
    album_id INTEGER PRIMARY KEY REFERENCES albums (id),
    target REAL,                   -- what the owner is willing to pay
    added_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS price_history (
    album_id INTEGER NOT NULL REFERENCES albums (id),
    checked_at REAL NOT NULL,
    lowest REAL,
    vg_plus REAL,
    currency TEXT
);

-- Records played on the turntable.
CREATE TABLE IF NOT EXISTS spins (
    album_id INTEGER NOT NULL REFERENCES albums (id),
    played_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS http_cache (
    url TEXT PRIMARY KEY,
    body TEXT,                     -- NULL records a "not found" answer
    fetched_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tracklists (
    album_id INTEGER NOT NULL REFERENCES albums (id),
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    seconds REAL,
    PRIMARY KEY (album_id, position)
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")  # read while an update is writing
    conn.executescript(SCHEMA)
    return conn


def upsert_album(conn: sqlite3.Connection, artist: str, title: str, **extra) -> int:
    """Return the id of the canonical album, creating it if needed."""
    from .normalize import display_name, key

    artist_key, title_key = key(artist), key(title)
    conn.execute(
        "INSERT OR IGNORE INTO albums (artist, title, artist_key, title_key) VALUES (?, ?, ?, ?)",
        (artist, display_name(title), artist_key, title_key),
    )
    album_id = conn.execute(
        "SELECT id FROM albums WHERE artist_key = ? AND title_key = ?", (artist_key, title_key)
    ).fetchone()[0]
    for column, value in extra.items():
        if value is not None:
            conn.execute(f"UPDATE albums SET {column} = ? WHERE id = ?", (value, album_id))
    return album_id
