"""ListenBrainz: similar artists and their popular albums. Free, no key.

The similar artists endpoint lives on the experimental "labs" server, so it may
change. It is built from what ListenBrainz users play in the same sessions.
"""

from __future__ import annotations

from .http import DAY

SIMILAR = "https://labs.api.listenbrainz.org/similar-artists/json"
TOP_ALBUMS = "https://api.listenbrainz.org/1/popularity/top-release-groups-for-artist"
_ALGORITHM = ("session_based_days_7500_session_300_contribution_5_"
              "threshold_10_limit_100_filter_True_skip_30")


class ListenBrainz:
    def __init__(self, http):
        self.http = http

    def similar_artists(self, artist_mbid: str, limit: int = 8) -> list[tuple[str, str, float]]:
        """(name, artist id, closeness from 0 to 1 relative to the closest)."""
        data = self.http.get_json(
            SIMILAR, {"artist_mbids": artist_mbid, "algorithm": _ALGORITHM},
            max_age=30 * DAY) or []
        found = sorted(data, key=lambda a: -a.get("score", 0))[:limit]
        best = found[0].get("score") or 1 if found else 1
        return [(a["name"], a["artist_mbid"], a.get("score", 0) / best) for a in found]

    def top_albums(self, artist_mbid: str, limit: int = 4) -> list[str]:
        data = self.http.get_json(f"{TOP_ALBUMS}/{artist_mbid}", max_age=30 * DAY) or []
        groups = [item.get("release_group", {}) for item in data]
        return [g["name"] for g in groups if g.get("type") == "Album" and g.get("name")][:limit]
