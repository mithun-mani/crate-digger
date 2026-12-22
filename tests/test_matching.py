import tempfile
import unittest
from pathlib import Path

from crate_digger import library, matching, ranking
from crate_digger.sources.http import Http
from crate_digger.sources.musicbrainz import MusicBrainz

from .support import FakeTransport, History

CREDIT = [{"name": "Band", "artist": {"id": "artist-1", "name": "Band"}}]


def group(mbid, title, primary="Album", secondary=(), date="2001-01-01"):
    return {"id": mbid, "title": title, "primary-type": primary, "artist-credit": CREDIT,
            "secondary-types": list(secondary), "first-release-date": date}


def release(mbid, title, date, secondary=()):
    return {"date": date, "release-group": {
        "id": mbid, "title": title, "primary-type": "Album", "secondary-types": list(secondary)}}


def release_groups(query):
    for name, found in (("Record", group("rg-record", "Record")),
                        ("Hit", group("rg-single", "Hit", "Single")),
                        ("Lonely", group("rg-lonely", "Lonely", "Single"))):
        if f'releasegroup:"{name}"' in query["query"]:
            return {"release-groups": [found]}
    return {"release-groups": []}


def recordings(query):
    if 'recording:"Hit"' not in query["query"]:
        return {"recordings": []}
    return {"recordings": [{"title": "Hit", "artist-credit": CREDIT, "releases": [
        release("rg-best", "Greatest Hits", "1999", ["Compilation"]),
        release("rg-later", "Later Record", "2005"),
        release("rg-record", "Record", "2001"),
    ]}]}


class MusicBrainzMatchingTests(unittest.TestCase):
    def setUp(self):
        self.history = History()
        self.history.album("Record")
        self.history.play("Hit", "Hit")
        self.history.play("Lonely", "Lonely")
        self.history.play("Obscure", "Mystery Mix")
        self.conn = self.history.match()
        self.transport = FakeTransport({"release-group": release_groups, "recording": recordings})
        http = Http(self.conn, "test", transport=self.transport, sleep=lambda s: None)
        self.totals = matching.match_with_musicbrainz(self.conn, MusicBrainz(http))

    def match_for(self, album_key):
        return self.conn.execute(
            "SELECT m.status, a.title FROM track_matches m LEFT JOIN albums a ON a.id = m.album_id "
            "WHERE m.album_key = ?", (album_key,)).fetchone()

    def test_single_is_credited_to_earliest_studio_album(self):
        self.assertEqual(tuple(self.match_for("hit")), ("matched", "Record"))

    def test_single_without_a_parent_is_ignored(self):
        self.assertEqual(self.match_for("lonely")["status"], "ignored")

    def test_unknown_release_goes_to_review_and_can_be_fixed(self):
        self.assertEqual(self.totals["review"], 1)
        item = matching.review_list(self.conn)[0]
        matching.resolve(self.conn, item["artist_key"], item["album_key"], "Record")
        self.assertEqual(tuple(self.match_for("mystery mix")), ("manual", "Record"))
        self.assertEqual(matching.review_list(self.conn), [])

    def test_only_albums_are_recommended(self):
        ranking.rebuild(self.conn)
        self.assertEqual([r["title"] for r in ranking.recommendations(self.conn)], ["Record"])


class LocalMatchingTests(unittest.TestCase):
    def test_single_and_compilation_tracks_join_the_album(self):
        history = History()
        history.album("Record")
        history.play("Song 1", "Song 1")
        history.play("Song 2", "Big Compilation")
        history.play("Song 3", "Record (Deluxe Edition)")
        titles = [r[0] for r in history.match().execute(
            "SELECT DISTINCT a.title FROM track_matches m JOIN albums a ON a.id = m.album_id")]
        self.assertEqual(titles, ["Record"])


class CollectionTests(unittest.TestCase):
    def test_discogs_csv_marks_owned(self):
        history = History()
        history.album("Record")
        conn = history.match()
        ranking.rebuild(conn)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "collection.csv")
            path.write_text("Artist,Title\nBand (2),Record (Remastered)\n", encoding="utf-8")
            self.assertEqual(library.import_discogs_csv(conn, path), 1)
        self.assertEqual(ranking.recommendations(conn), [])


if __name__ == "__main__":
    unittest.main()
