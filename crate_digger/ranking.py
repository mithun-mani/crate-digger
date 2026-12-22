"""Combine taste, acclaim, vinyl factors and price, then sort and filter."""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from .explain import explain
from .scoring import album_stats, is_likely_single

PRICE_SCALE = 30.0  # price at which an album counts as half as affordable
# An album is "barely played" below either of these.
BARELY_PLAYS = 10
BARELY_TRACKS = 3
KINDS = ("history", "discovery", "barely", "explore")


def is_barely_played(signals: dict) -> bool:
    return signals["plays"] < BARELY_PLAYS or signals["tracks_heard"] < BARELY_TRACKS


def _kind_matches(wanted: str, kind: str, signals: dict) -> bool:
    barely = kind == "history" and is_barely_played(signals)
    if wanted == "barely":
        return barely
    if wanted == "explore":  # anything the owner does not really know yet
        return barely or kind == "discovery"
    return kind == wanted


def affordability(price: float | None) -> float:
    return 0.3 if price is None else 1 / (1 + price / PRICE_SCALE)


def _rating(album, price) -> tuple[float | None, int, str]:
    if price and price["rating"] and price["rating_votes"] >= album["rating_votes"]:
        return price["rating"], price["rating_votes"], "Discogs"
    return album["rating"], album["rating_votes"], "MusicBrainz"


def rebuild(conn: sqlite3.Connection) -> int:
    """Recompute every recommendation from what is stored locally."""
    albums = {row["id"]: row for row in conn.execute("SELECT * FROM albums")}
    prices = {row["album_id"]: row for row in conn.execute("SELECT * FROM prices")}
    history = [s for s in album_stats(conn) if not is_likely_single(conn, s.album_id)]

    genre_weight: dict[str, float] = {}
    artist_score: dict[str, float] = {}
    for stats in history:
        album = albums[stats.album_id]
        for genre in json.loads(album["genres"]):
            genre_weight[genre] = genre_weight.get(genre, 0) + stats.weighted_plays
        best = artist_score.get(album["artist_key"], 0)
        artist_score[album["artist_key"]] = max(best, stats.score)
    top_genres = set(sorted(genre_weight, key=genre_weight.get, reverse=True)[:8])

    entries = [(s.album_id, "history", s.score, s.signals()) for s in history]
    played = {s.album_id: s.plays for s in history}
    for row in conn.execute("SELECT * FROM candidates"):
        if played.get(row["album_id"], 0) >= 3 or row["album_id"] not in albums:
            continue
        from .normalize import key
        affinity = artist_score.get(key(row["source_artist"]), 50) / 100
        shared = [g for g in json.loads(albums[row["album_id"]]["genres"]) if g in top_genres]
        taste = 60 * row["similarity"] * affinity + 5 * min(len(shared), 3)
        taste /= 1 + 0.1 * (row["popularity_rank"] - 1)
        signals = {"source_artist": row["source_artist"], "similarity": row["similarity"],
                   "shared_genres": shared[:3]}
        entries = [e for e in entries if e[0] != row["album_id"]]
        entries.append((row["album_id"], "discovery", round(taste, 1), signals))

    # Artists whose records get played on the turntable earn a small boost.
    spins = dict(conn.execute(
        "SELECT a.artist_key, COUNT(*) FROM spins s JOIN albums a ON a.id = s.album_id "
        "GROUP BY a.artist_key").fetchall())
    conn.execute("DELETE FROM recommendations")
    this_year = date.today().year
    for album_id, kind, taste, signals in entries:
        album, price = albums[album_id], prices.get(album_id)
        rating, votes, source = _rating(album, price)
        played_records = spins.get(album["artist_key"], 0)
        if played_records:
            taste = round(min(100.0, taste + min(played_records, 5)), 1)
            signals["artist_spins"] = played_records
        signals |= {"rating": rating, "rating_votes": votes, "rating_source": source}
        # Ratings with few votes are pulled toward an average of 3.5.
        acclaim = ((rating or 3.5) * votes + 3.5 * 10) / (votes + 10) / 5
        latest = price["latest_pressing_year"] if price else None
        vinyl = 0.0
        if price and price["pressings"] != "[]":
            vinyl = 0.5 + (0.5 if latest and latest >= this_year - 5 else 0)
        rank = 0.65 * taste + 15 * acclaim + 10 * vinyl \
            + 10 * affordability(price["lowest"] if price else None)
        conn.execute(
            "INSERT INTO recommendations VALUES (?, ?, ?, ?, ?, ?)",
            (album_id, kind, taste, round(rank, 2), json.dumps(signals), explain(kind, signals)),
        )
    conn.commit()
    return len(entries)


SORTS = ("best", "taste", "value", "price")
BASES = ("lowest", "vg_plus")


def recommendations(conn: sqlite3.Connection, *, sort: str = "best",
                    max_price: float | None = None, genre: str | None = None,
                    decade: int | None = None, pressing: str | None = None,
                    owned: str = "no", kind: str | None = None,
                    limit: int | None = None, basis: str = "lowest") -> list[dict]:
    """Filtered, sorted picks. `owned` is "no", "only" or "all".

    `basis` chooses which price is shown, filtered and sorted on: the lowest
    listing in any condition, or the estimate for a VG+ copy.
    """
    if sort not in SORTS:
        raise ValueError(f"sort must be one of {', '.join(SORTS)}")
    if kind and kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if basis not in BASES:
        raise ValueError(f"basis must be one of {', '.join(BASES)}")
    wished = {row[0] for row in conn.execute("SELECT album_id FROM wishlist")}
    marks: dict[tuple[str, str], set[str]] = {}
    for row in conn.execute("SELECT * FROM marks"):
        marks.setdefault((row["artist_key"], row["title_key"]), set()).add(row["mark"])

    items = []
    for row in conn.execute(
        """
        SELECT r.*, a.artist, a.title, a.artist_key, a.title_key, a.year, a.genres, a.mbid,
               p.lowest, p.currency, p.release_id, p.num_for_sale, p.pressings, p.is_sample,
               p.fetched_at
        FROM recommendations r
        JOIN albums a ON a.id = r.album_id
        LEFT JOIN prices p ON p.album_id = r.album_id
        """
    ):
        flags = marks.get((row["artist_key"], row["title_key"]), set())
        is_owned = "owned" in flags
        if "hidden" in flags or (owned == "no" and is_owned) or (owned == "only" and not is_owned):
            continue
        genres = json.loads(row["genres"])
        if genre and genre not in genres:
            continue
        if decade is not None and (row["year"] is None or row["year"] // 10 * 10 != decade):
            continue
        signals = json.loads(row["signals"])
        if kind and not _kind_matches(kind, row["kind"], signals):
            continue
        price, release_id = row["lowest"], row["release_id"]
        pressings = json.loads(row["pressings"] or "[]")
        usable = [p for p in pressings if not pressing or pressing in p["tags"]]
        if pressing and not usable:
            continue
        if basis == "vg_plus":
            estimated = [p for p in usable if (p.get("suggested") or {}).get("vg_plus")]
            cheapest = min(estimated, key=lambda p: p["suggested"]["vg_plus"], default=None)
            price = cheapest["suggested"]["vg_plus"] if cheapest else None
        elif pressing:
            cheapest = min((p for p in usable if p["lowest"] is not None),
                           key=lambda p: p["lowest"], default=None)
            price = cheapest["lowest"] if cheapest else None
        else:
            cheapest = next((p for p in pressings
                             if release_id and p["release_id"] == release_id), None)
        if cheapest:
            release_id = cheapest["release_id"]
        elif pressing:
            release_id = usable[0]["release_id"]
        suggested = (cheapest or {}).get("suggested") or {}
        if max_price is not None and (price is None or price > max_price):
            continue
        items.append({
            "album_id": row["album_id"], "artist": row["artist"], "title": row["title"],
            "year": row["year"], "genres": genres, "mbid": row["mbid"], "kind": row["kind"],
            "taste": row["taste"], "rank": row["rank_score"], "price": price,
            "value": round(row["taste"] * affordability(price), 1) if price is not None else None,
            "currency": row["currency"], "release_id": release_id,
            "num_for_sale": row["num_for_sale"], "pressings": pressings,
            "suggested": suggested, "basis": basis, "wished": row["album_id"] in wished,
            "sample_price": bool(row["is_sample"]), "priced_at": row["fetched_at"],
            "barely": row["kind"] == "history" and is_barely_played(signals),
            "owned": is_owned, "explanation": row["explanation"],
        })

    order = {
        "best": lambda i: -i["rank"],
        "taste": lambda i: -i["taste"],
        "value": lambda i: (i["value"] is None, -(i["value"] or 0), -i["taste"]),
        "price": lambda i: (i["price"] is None, i["price"] or 0, -i["taste"]),
    }
    items.sort(key=order[sort])
    return items[:limit] if limit else items


def filter_options(conn: sqlite3.Connection) -> dict:
    genres: dict[str, int] = {}
    decades: set[int] = set()
    for row in conn.execute(
        "SELECT a.genres, a.year FROM recommendations r JOIN albums a ON a.id = r.album_id"
    ):
        for genre in json.loads(row["genres"]):
            genres[genre] = genres.get(genre, 0) + 1
        if row["year"]:
            decades.add(row["year"] // 10 * 10)
    return {"genres": sorted(genres, key=lambda g: (-genres[g], g)), "decades": sorted(decades),
            "pressings": ["original", "reissue", "colored", "180g"]}
