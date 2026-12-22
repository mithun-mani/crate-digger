"""Discogs API: vinyl pressings, marketplace prices and community ratings.

Discogs publishes the lowest listed price (any condition), not a median. It also
suggests a price per condition, but only to accounts with seller settings filled
in, so that part is optional.
"""

from __future__ import annotations

import re
import statistics

from ..normalize import display_name, similarity
from .http import DAY, SourceError

BASE = "https://api.discogs.com"
PRICE_MAX_AGE = 6 * 3600.0  # Discogs terms limit how stale shown prices may be.

_COLOURS = re.compile(r"\b(colou?red|clear|red|blue|green|yellow|white|orange|pink|purple|gold|"
                      r"silver|splatter|marble[d]?|picture disc|pic)\b", re.IGNORECASE)


def pressing_tags(version: dict, album_year: int | None) -> list[str]:
    text = f"{version.get('format', '')}"
    year = str(version.get("released") or "")[:4]
    reissue = bool(re.search(r"\b(RE|RM|RP|Reissue|Repress|Remastered)\b", text))
    if album_year and year.isdigit() and int(year) > album_year + 1:
        reissue = True
    tags = ["reissue" if reissue else "original"]
    if _COLOURS.search(text):
        tags.append("colored")
    if "180" in text:
        tags.append("180g")
    return tags


def _is_album_pressing(version: dict) -> bool:
    text = version.get("format", "")
    if re.search(r"Unofficial|Test Pressing|Single\b|Promo|Box", text):
        return False
    return bool(re.search(r"\b(LP|Album)\b", text))


class Discogs:
    def __init__(self, http, token: str, currency: str = "USD"):
        self.http = http
        self.token = token
        self.currency = currency

    def _get(self, path: str, max_age: float = 7 * DAY, cache_missing: bool = True, **params):
        return self.http.get_json(
            f"{BASE}/{path}", params, max_age=max_age, cache_missing=cache_missing,
            headers={"Authorization": f"Discogs token={self.token}"},
        )

    def vinyl_collection(self) -> list[tuple[str, str]]:
        """(artist, title) of every vinyl record in the owner's collection.

        CDs and tapes are skipped: owning one does not mean owning the record.
        """
        me = self._get("oauth/identity", max_age=0) or {}
        if not me.get("username"):
            raise SourceError("Discogs did not say whose token this is")
        owned, page = [], 1
        while True:
            data = self._get(f"users/{me['username']}/collection/folders/0/releases",
                             max_age=0, per_page=100, page=page) or {}
            for item in data.get("releases", []):
                info = item.get("basic_information") or {}
                formats = {f.get("name") for f in info.get("formats") or []}
                if "Vinyl" in formats and info.get("artists") and info.get("title"):
                    owned.append((info["artists"][0]["name"], info["title"]))
            if page >= (data.get("pagination") or {}).get("pages", 1):
                return owned
            page += 1

    def find_master(self, artist: str, title: str) -> int | None:
        """The album with this name that most people own.

        The first search hit is often the single named after the album.
        """
        data = self._get("database/search", type="master", artist=artist,
                         release_title=display_name(title), per_page=20) or {}
        results = data.get("results") or []
        if not results:  # some names defeat the field search, such as "The B-52's"
            data = self._get("database/search", type="master",
                             q=f"{artist} {display_name(title)}", per_page=20) or {}
            results = [r for r in data.get("results") or []
                       if similarity(r.get("title", "").split(" - ", 1)[-1], title) >= 0.85]
        if not results:
            return None

        def preference(result):
            formats = set(result.get("format") or [])
            name = result.get("title", "").split(" - ", 1)[-1]
            return (similarity(name, title) >= 0.85,
                    bool(formats & {"Album", "LP"}) and "Single" not in formats,
                    (result.get("community") or {}).get("have", 0))

        return max(results, key=preference)["id"]

    def suggested_prices(self, release_id: int) -> dict:
        """Estimates for Near Mint and VG+ copies, or {} if unavailable."""
        # A 404 here usually means seller settings are missing, which can change.
        data = self._get(f"marketplace/price_suggestions/{release_id}", cache_missing=False) or {}
        found = {"near_mint": data.get("Near Mint (NM or M-)"),
                 "vg_plus": data.get("Very Good Plus (VG+)")}
        return {name: round(entry["value"], 2) for name, entry in found.items() if entry}

    def vinyl_versions(self, master_id: int) -> list[dict]:
        data = self._get(f"masters/{master_id}/versions", format="Vinyl", per_page=100) or {}
        return [v for v in data.get("versions", []) if _is_album_pressing(v)]

    def going_rate(self, artist: str, title: str, master_id: int | None = None) -> dict:
        """What common copies of an old record are listed at right now.

        `typical` is the middle of the cheapest listings for the three most owned
        pressings. It ignores condition and shipping.
        """
        found = {"typical": None, "lowest": None, "for_sale": 0, "master_id": None,
                 "image": None}
        master = master_id or self.find_master(artist, title)
        if master is None:
            return found
        summary = self._get(f"masters/{master}", max_age=PRICE_MAX_AGE) or {}
        versions = sorted(
            self.vinyl_versions(master),
            key=lambda v: -v.get("stats", {}).get("community", {}).get("in_collection", 0))
        prices = []
        for version in versions[:3]:
            stats = self._get(f"marketplace/stats/{version['id']}", max_age=PRICE_MAX_AGE,
                              curr_abbr=self.currency) or {}
            value = (stats.get("lowest_price") or {}).get("value")
            if value is not None:
                prices.append(value)
        return {
            "typical": round(statistics.median(prices), 2) if prices else None,
            "lowest": summary.get("lowest_price"),
            "for_sale": summary.get("num_for_sale") or 0,
            "master_id": master,
            "image": next((i.get("uri") for i in summary.get("images") or []), None),
        }

    def album_offer(self, artist: str, title: str, album_year: int | None) -> dict:
        """Prices for a handful of representative vinyl pressings."""
        empty = {"lowest": None, "release_id": None, "num_for_sale": 0, "pressings": [],
                 "latest_pressing_year": None, "rating": None, "rating_votes": 0}
        master = self.find_master(artist, title)
        if master is None:
            return empty
        versions = self.vinyl_versions(master)
        if not versions:
            return empty

        def owned_by(v):
            return v.get("stats", {}).get("community", {}).get("in_collection", 0)

        def year(v):
            text = str(v.get("released") or "")[:4]
            return int(text) if text.isdigit() else 0

        popular = sorted(versions, key=owned_by, reverse=True)
        newest = sorted(versions, key=year, reverse=True)
        chosen = {v["id"]: v for v in popular[:3] + newest[:2]}

        pressings = []
        for release_id, version in chosen.items():
            stats = self._get(f"marketplace/stats/{release_id}", max_age=PRICE_MAX_AGE,
                              curr_abbr=self.currency) or {}
            price = stats.get("lowest_price") or {}
            pressings.append({
                "release_id": release_id,
                "year": year(version) or None,
                "format": version.get("format", ""),
                "label": version.get("label", ""),
                "tags": pressing_tags(version, album_year),
                "lowest": price.get("value"),
                "num_for_sale": stats.get("num_for_sale") or 0,
                "suggested": self.suggested_prices(release_id),
            })
        priced = [p for p in pressings if p["lowest"] is not None]
        cheapest = min(priced, key=lambda p: p["lowest"], default=None)
        release = self._get(f"releases/{popular[0]['id']}") or {}
        rating = release.get("community", {}).get("rating", {})
        return {
            "lowest": cheapest["lowest"] if cheapest else None,
            "release_id": cheapest["release_id"] if cheapest else popular[0]["id"],
            "num_for_sale": sum(p["num_for_sale"] for p in pressings),
            "pressings": pressings,
            "latest_pressing_year": max((year(v) for v in versions), default=0) or None,
            "rating": rating.get("average") or None,
            "rating_votes": rating.get("count") or 0,
        }
