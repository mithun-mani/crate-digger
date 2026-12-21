"""What to look for in a record shop: albums to hunt and artists to flip through."""

from __future__ import annotations

import sqlite3

from . import classics
from .discovery import top_artists
from .normalize import key
from .ranking import recommendations

MAX_PICKS = 100
FAVORITE_ARTISTS = 40


def build(conn: sqlite3.Connection, prices: dict | None = None) -> dict:
    """Everything for the shop, best first. Owned and hidden albums are left out.

    Filtering and sorting happen in the page, so it stays quick while shopping.
    `prices` are the checked Discogs prices for the dollar bin classics.
    """
    everything = recommendations(conn, sort="best", owned="all")
    picks = [p for p in everything if not p["owned"]]
    picks.sort(key=lambda p: not p["wished"])  # stable: the wishlist survives the cut
    albums = [{
        "artist": p["artist"], "title": p["title"], "year": p["year"], "cover": p["mbid"],
        "source": "picks", "wished": p["wished"],
        "new": p["kind"] == "discovery" or p["barely"],
        "online": p["price"], "sample": p["sample_price"], "note": "",
        # The most modest VG+ estimate among pressings: a shop copy could be any of them.
        "fair": min((x["suggested"]["vg_plus"] for x in p["pressings"]
                     if (x.get("suggested") or {}).get("vg_plus")), default=None),
        "genres": sorted(set().union(*map(classics.families_of, p["genres"]), set())),
    } for p in picks[:MAX_PICKS]]

    listed = {(key(a["artist"]), key(a["title"])) for a in albums}
    suggested = classics.suggest(conn, prices)
    for group, source in (("for_you", "classic"), ("staples", "staple")):
        for c in suggested[group]:
            if (key(c["artist"]), key(c["title"])) in listed:
                continue
            albums.append({
                "artist": c["artist"], "title": c["title"], "year": c["year"],
                "cover": c["cover"], "source": source, "wished": False, "new": True,
                "online": c["typical"], "sample": False, "note": c["note"], "fair": None,
                "genres": c["families"],
            })

    artists = {key(name): name for name, _ in top_artists(conn, FAVORITE_ARTISTS)}
    for pick in everything:  # artists suggested but not yet played
        if pick["kind"] == "discovery":
            artists.setdefault(key(pick["artist"]), pick["artist"])
    return {"albums": albums, "artists": [artists[k] for k in sorted(artists)]}
