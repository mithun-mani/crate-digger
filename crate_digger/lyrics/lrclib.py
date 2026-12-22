"""Fetch lyrics from LRCLIB (https://lrclib.net), a free open database."""

from __future__ import annotations

from ..normalize import display_name, similarity
from . import lrc

BASE = "https://lrclib.net/api"


def find_lyrics(http, artist: str, title: str, album: str | None = None,
                duration: float | None = None) -> dict:
    """Return {"lines": [...], "plain": str|None, "instrumental": bool}."""
    record = None
    if duration:
        record = http.get_json(f"{BASE}/get", {
            "artist_name": artist, "track_name": title, "album_name": album,
            "duration": int(round(duration)),
        })
    if not record or not record.get("syncedLyrics"):
        results = http.get_json(f"{BASE}/search", {
            "artist_name": artist, "track_name": display_name(title)}) or []
        good = [r for r in results
                if similarity(r.get("trackName", ""), title) >= 0.85
                and similarity(r.get("artistName", ""), artist) >= 0.7]
        if good:
            # Synced first, then the closest running time to this pressing.
            record = min(good, key=lambda r: (
                not r.get("syncedLyrics"),
                abs((r.get("duration") or 0) - duration) if duration else 0,
            ))
    record = record or {}
    return {
        "lines": lrc.parse(record.get("syncedLyrics") or ""),
        "plain": record.get("plainLyrics"),
        "instrumental": bool(record.get("instrumental")),
    }
