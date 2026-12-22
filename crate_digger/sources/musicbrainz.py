"""MusicBrainz web service (https://musicbrainz.org/ws/2)."""

from __future__ import annotations

from collections import Counter

from ..normalize import display_name, similarity

BASE = "https://musicbrainz.org/ws/2"
# Secondary release group types that are still a normal album to buy on vinyl.
_ALBUM_LIKE = {"Soundtrack", "Live", "Mixtape/Street"}


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _year(date: str | None) -> int | None:
    return int(date[:4]) if date and date[:4].isdigit() else None


def _credit(item: dict) -> tuple[str, str | None]:
    credits = item.get("artist-credit") or []
    name = "".join(c.get("name", "") + c.get("joinphrase", "") for c in credits)
    mbid = credits[0].get("artist", {}).get("id") if credits else None
    return name, mbid


def artist_matches(item: dict, artist: str) -> bool:
    """Compare against the full credit and against each credited artist."""
    names = [_credit(item)[0]] + [c.get("name", "") for c in item.get("artist-credit") or []]
    return any(similarity(name, artist) >= 0.85 for name in names)


def _group(item: dict) -> dict:
    name, artist_mbid = _credit(item)
    return {
        "mbid": item["id"],
        "title": item.get("title", ""),
        "artist": name,
        "artist_mbid": artist_mbid,
        "primary": item.get("primary-type"),
        "secondary": item.get("secondary-types") or [],
        "year": _year(item.get("first-release-date")),
    }


def is_album(group: dict) -> bool:
    return group["primary"] == "Album" and set(group["secondary"]) <= _ALBUM_LIKE


class MusicBrainz:
    def __init__(self, http):
        self.http = http

    def _get(self, path: str, **params):
        return self.http.get_json(f"{BASE}/{path}", {**params, "fmt": "json"})

    def find_release_group(self, artist: str, title: str) -> dict | None:
        """Best release group with this name, preferring albums over singles."""
        query = f"releasegroup:{_quote(display_name(title))} AND artist:{_quote(artist)}"
        data = self._get("release-group", query=query, limit=25) or {}
        matches = [
            _group(item) for item in data.get("release-groups", [])
            if similarity(item.get("title", ""), title) >= 0.9 and artist_matches(item, artist)
        ]
        if not matches:
            return None
        rank = {"Album": 1, "EP": 2, "Single": 3}
        return min(matches, key=lambda g: (
            not is_album(g), rank.get(g["primary"], 4), -similarity(g["title"], title),
            g["year"] or 9999,
        ))

    def find_parent_album(self, artist: str, track: str) -> dict | None:
        """The earliest studio album that contains this recording."""
        query = (f"recording:{_quote(display_name(track))} AND artist:{_quote(artist)} "
                 "AND primarytype:album AND status:official")
        data = self._get("recording", query=query, limit=100) or {}
        found = []
        for recording in data.get("recordings", []):
            if similarity(recording.get("title", ""), track) < 0.9:
                continue
            if not artist_matches(recording, artist):
                continue
            for release in recording.get("releases", []):
                group = release.get("release-group", {})
                if group.get("primary-type") != "Album" or group.get("secondary-types"):
                    continue
                # Various artists releases are compilations even if not tagged so.
                if release.get("artist-credit") and not artist_matches(release, artist):
                    continue
                found.append((release.get("date") or "9999", group["id"], {
                    "mbid": group["id"],
                    "title": group.get("title") or release.get("title", ""),
                    "artist": artist,
                    "artist_mbid": _credit(recording)[1],
                    "primary": "Album",
                    "secondary": [],
                    "year": _year(release.get("date")),
                }))
        return min(found, key=lambda f: f[:2])[2] if found else None

    def album_details(self, mbid: str) -> dict:
        data = self._get(f"release-group/{mbid}", inc="genres+ratings+artist-credits") or {}
        genres = sorted(data.get("genres") or [], key=lambda g: -g.get("count", 0))
        rating = data.get("rating") or {}
        return {
            "year": _year(data.get("first-release-date")),
            "genres": [g["name"] for g in genres[:4]],
            "rating": rating.get("value"),
            "rating_votes": rating.get("votes-count") or 0,
            "artist_mbid": _credit(data)[1],
        }

    def artist_albums(self, artist_mbid: str) -> list[dict]:
        data = self._get("release-group", artist=artist_mbid, type="album", limit=100) or {}
        groups = [_group(item) for item in data.get("release-groups", [])]
        return [g for g in groups if g["primary"] == "Album" and not g["secondary"] and g["year"]]

    def tracklist(self, mbid: str) -> list[tuple[str, float | None]]:
        """Tracks of the most common official edition of a release group."""
        data = self._get("release", **{"release-group": mbid}, status="official",
                         inc="recordings", limit=50) or {}
        editions = []
        for release in data.get("releases", []):
            tracks = [
                (t.get("title", ""), t["length"] / 1000 if t.get("length") else None)
                for medium in release.get("media", [])
                for t in medium.get("tracks", [])
            ]
            if tracks:
                editions.append((release.get("date") or "9999", tracks))
        if not editions:
            return []
        usual = Counter(len(tracks) for _, tracks in editions).most_common(1)[0][0]
        return min((e for e in editions if len(e[1]) == usual), key=lambda e: e[0])[1]
