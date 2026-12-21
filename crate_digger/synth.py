"""Generate a synthetic streaming history in the exact Spotify export schema."""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .catalog import ALBUMS

END = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _seconds(artist: str, track: str) -> int:
    return 150 + random.Random(f"{artist}|{track}").randrange(150)


def _uri(artist: str, track: str) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    rng = random.Random(f"uri|{artist}|{track}")
    return "spotify:track:" + "".join(rng.choice(alphabet) for _ in range(22))


def _record(when: datetime, ms: int, *, track=None, artist=None, album=None,
            start="trackdone", end="trackdone", shuffle=False, episode=None) -> dict:
    return {
        "ts": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "username": "sample_user_123",
        "platform": "Windows 10 (10.0.19045; x64)",
        "ms_played": ms,
        "conn_country": "US",
        "ip_addr_decrypted": "192.0.2.1",
        "user_agent_decrypted": "unknown",
        "master_metadata_track_name": track,
        "master_metadata_album_artist_name": artist,
        "master_metadata_album_name": album,
        "spotify_track_uri": _uri(artist, track) if track else None,
        "episode_name": episode,
        "episode_show_name": "Sample Show" if episode else None,
        "spotify_episode_uri": "spotify:episode:sample" if episode else None,
        "reason_start": start,
        "reason_end": end,
        "shuffle": shuffle,
        "skipped": None if random.random() < 0.3 else end == "fwdbtn",
        "offline": False,
        "offline_timestamp": 0,
        "incognito_mode": False,
    }


def generate(plays: int = 6000, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    random.seed(seed)
    # A long-tailed taste: a few favorites, many albums heard now and then.
    order = ALBUMS[:]
    rng.shuffle(order)
    weights = [1 / (rank + 1) ** 0.9 for rank in range(len(order))]
    records: list[dict] = []
    when = END - timedelta(days=900)

    def add(album, index, *, source=None, finish=True, shuffle=False, start="trackdone"):
        nonlocal when
        track = album["tracks"][index]
        full = _seconds(album["artist"], track)
        played = full if finish else rng.randrange(3, max(4, full // 2))
        when += timedelta(seconds=played + 1)
        records.append(_record(
            when, played * 1000, track=track, artist=album["artist"],
            album=source or album["album"], start=start,
            end="trackdone" if finish else "fwdbtn", shuffle=shuffle,
        ))

    while len(records) < plays:
        when += timedelta(hours=rng.expovariate(1 / 8.0))
        album = rng.choices(order, weights)[0]
        size = len(album["tracks"])
        style = rng.random()
        if style < 0.18:  # front to back
            for index in range(size):
                add(album, index, finish=rng.random() > 0.03)
        elif style < 0.30:  # played from a single, named after the track
            index = min(size - 1, 1 + album["year"] % max(1, size - 1))
            for _ in range(rng.randrange(1, 4)):
                add(album, index, source=album["tracks"][index], start="clickrow")
        elif style < 0.36:  # deluxe or remastered edition
            for index in rng.sample(range(size), min(3, size)):
                add(album, index, source=f"{album['album']} (Deluxe Edition)",
                    finish=rng.random() > 0.2, start="clickrow")
        elif style < 0.40:  # from a compilation
            add(album, rng.randrange(size), source="Indie Anthems Collected", start="clickrow")
        elif style < 0.45:  # podcast episode
            minutes = rng.randrange(5, 60)
            when += timedelta(minutes=minutes)
            records.append(_record(when, minutes * 60000, episode="Sample Episode"))
        else:  # shuffle or playlist listening
            for _ in range(rng.randrange(2, 9)):
                pick = rng.choices(order, weights)[0]
                add(pick, rng.randrange(len(pick["tracks"])),
                    finish=rng.random() > 0.25, shuffle=True)
    return [record for record in records if record["ts"] < END.strftime("%Y-%m-%d")][:plays]


def write_history(folder: str | Path, plays: int = 6000, seed: int = 7) -> list[Path]:
    """Write the history split by year, like the real export."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    by_year: dict[str, list[dict]] = {}
    for record in generate(plays, seed):
        by_year.setdefault(record["ts"][:4], []).append(record)
    paths = []
    for number, (year, records) in enumerate(sorted(by_year.items())):
        path = folder / f"Streaming_History_Audio_{year}_{number}.json"
        path.write_text(json.dumps(records, indent=1), encoding="utf-8")
        paths.append(path)
    video = folder / "Streaming_History_Video_2026.json"
    video.write_text("[]", encoding="utf-8")
    return paths
