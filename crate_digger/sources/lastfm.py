"""Last.fm API, used for similar artists. Free key, non-commercial use only."""

from __future__ import annotations

from .http import DAY

BASE = "https://ws.audioscrobbler.com/2.0/"


class LastFm:
    def __init__(self, http, api_key: str):
        self.http = http
        self.api_key = api_key

    def _get(self, method: str, **params) -> dict:
        params = {"method": method, "api_key": self.api_key, "format": "json",
                  "autocorrect": 1, **params}
        return self.http.get_json(BASE, params, max_age=30 * DAY) or {}

    def similar_artists(self, artist: str, limit: int = 8) -> list[tuple[str, float]]:
        data = self._get("artist.getsimilar", artist=artist, limit=limit)
        return [(a["name"], float(a.get("match", 0)))
                for a in data.get("similarartists", {}).get("artist", [])]

    def top_albums(self, artist: str, limit: int = 4) -> list[str]:
        data = self._get("artist.gettopalbums", artist=artist, limit=limit)
        return [a["name"] for a in data.get("topalbums", {}).get("album", [])
                if a.get("name") and a["name"] != "(null)"]
