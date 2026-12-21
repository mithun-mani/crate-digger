"""A list to take to a record shop: albums to hunt and artists to flip through."""

from __future__ import annotations

import sqlite3

from .discovery import top_artists
from .normalize import key
from .ranking import recommendations

SHOW = ("all", "explore", "wishlist")
MAX_ALBUMS = 100
FAVORITE_ARTISTS = 40


def build(conn: sqlite3.Connection, show: str = "all", max_price: float | None = None) -> dict:
    """Albums and artists in shelf order. Owned and hidden albums are left out.

    `max_price` keeps albums listed online at or under that price, a sign that
    cheap copies turn up. Wishlist albums are always included.
    """
    if show not in SHOW:
        raise ValueError(f"show must be one of {', '.join(SHOW)}")
    everything = recommendations(conn, sort="best", owned="all")
    picks = [p for p in everything if not p["owned"]]
    if show == "explore":
        picks = [p for p in picks if p["wished"] or p["barely"] or p["kind"] == "discovery"]
    elif show == "wishlist":
        picks = [p for p in picks if p["wished"]]
    if max_price is not None:
        picks = [p for p in picks
                 if p["wished"] or (p["price"] is not None and p["price"] <= max_price)]
    picks.sort(key=lambda p: not p["wished"])  # stable: the wishlist survives the cut
    albums = [{
        "artist": p["artist"], "title": p["title"], "year": p["year"], "wished": p["wished"],
        "new": p["kind"] == "discovery", "online": p["price"],
        # The most modest VG+ estimate among pressings: a shop copy could be any of them.
        "fair": min((x["suggested"]["vg_plus"] for x in p["pressings"]
                     if (x.get("suggested") or {}).get("vg_plus")), default=None), "sample": p["sample_price"],
    } for p in picks[:MAX_ALBUMS]]
    albums.sort(key=lambda a: (key(a["artist"]), a["year"] or 0, key(a["title"])))

    artists = {key(name): name for name, _ in top_artists(conn, FAVORITE_ARTISTS)}
    for pick in everything:  # artists suggested but not yet played
        if pick["kind"] == "discovery":
            artists.setdefault(key(pick["artist"]), pick["artist"])
    return {"albums": albums, "artists": [artists[k] for k in sorted(artists)]}
