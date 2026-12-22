"""The update steps, shared by the command line and the web app."""

from __future__ import annotations

import sqlite3

from . import classics, discovery, enrich, ingest, library, matching, ranking
from .sources.discogs import Discogs
from .sources.http import Http, SourceError, prune_cache
from .sources.listenbrainz import ListenBrainz
from .sources.musicbrainz import MusicBrainz

# How far each step goes when run as part of a full update.
DEFAULT_LIMITS = {"match": 300, "enrich": 150, "discover": 20, "prices": 75, "wishlist": 1000,
                  "hunt": 100, "classics": 1000, "collection": 1}
STEPS = ("collection", "match", "enrich", "discover", "prices")


def import_history(conn: sqlite3.Connection, folder: str) -> str:
    stats = ingest.ingest_folder(conn, folder)
    matching.match_locally(conn)
    ranking.rebuild(conn)
    return ", ".join(f"{name.replace('_', ' ')}: {count}" for name, count in stats.items())


def run(conn: sqlite3.Connection, config, steps, progress=lambda message: None,
        limit: int | None = None) -> None:
    """Run steps that talk to outside services. Picks are rebuilt even on failure."""
    prune_cache(conn)
    http = Http(conn, config.user_agent)
    mb = MusicBrainz(http)

    def size(step):
        return DEFAULT_LIMITS[step] if limit is None else limit

    try:
        for step in steps:
            if step == "match":
                totals = matching.match_with_musicbrainz(conn, mb, size(step), progress)
                progress("Matched {matched}, needs review {review}, ignored {ignored}"
                         .format(**totals))
            elif step == "enrich":
                progress(f"Added details for {enrich.enrich(conn, mb, size(step), progress)} albums")
            elif step == "discover":
                found = discovery.discover(conn, mb, ListenBrainz(http), size(step), progress)
                progress(f"Found {found} new candidates")
                progress(f"Added details for {enrich.enrich(conn, mb, 100, progress)} albums")
            elif step in ("prices", "wishlist", "hunt"):
                if not config.discogs_token:
                    if list(steps) == [step]:
                        raise SourceError("Set discogs_token in config.toml to fetch prices")
                    progress("No Discogs token: skipping prices.")
                    continue
                only = None
                if step == "wishlist":
                    only = [row[0] for row in conn.execute("SELECT album_id FROM wishlist")]
                if step == "hunt":  # price what has not been listened to much
                    only = [pick["album_id"] for pick in ranking.recommendations(
                        conn, sort="taste", kind="explore") if pick["price"] is None]
                discogs = Discogs(http, config.discogs_token, config.currency)
                done = enrich.update_prices(conn, discogs, size(step), progress, only=only)
                progress(f"Priced {done} albums")
            elif step == "collection":
                if not config.discogs_token:
                    if list(steps) == [step]:
                        raise SourceError("Set discogs_token in config.toml to read your collection")
                    progress("No Discogs token: skipping your collection.")
                    continue
                records = Discogs(http, config.discogs_token, config.currency).vinyl_collection()
                progress(f"Your Discogs collection: {library.mark_discogs_owned(conn, records)} records")
                covers = library.find_cover_ids(conn, mb)
                progress(f"Found cover art for {covers} of them")
            elif step == "classics":
                if not config.discogs_token:
                    raise SourceError("Set discogs_token in config.toml to check prices")
                discogs = Discogs(http, config.discogs_token, config.currency)
                done = classics.check_prices(discogs, classics.price_file(config.db_path), progress)
                progress(f"Checked {done} classics")
            else:
                raise ValueError(f"Unknown step: {step}")
            ranking.rebuild(conn)
    finally:
        ranking.rebuild(conn)
