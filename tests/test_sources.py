import unittest

from crate_digger import db
from crate_digger.sources.discogs import Discogs, pressing_tags
from crate_digger.sources.listenbrainz import ListenBrainz
from crate_digger.sources.http import FailureGuard, Http, SourceError

from .support import FakeTransport


def client(routes, waits=None):
    transport = FakeTransport(routes)
    record = waits.append if waits is not None else lambda s: None
    return Http(db.connect(":memory:"), "test", transport=transport, sleep=record), transport


class HttpTests(unittest.TestCase):
    def test_caches_answers_without_storing_secrets(self):
        http, transport = client({"example": {"ok": 1}})
        for _ in range(2):
            self.assertEqual(http.get_json("https://example.org/a", {"token": "s3cret"}), {"ok": 1})
        self.assertEqual(len(transport.calls), 1)
        self.assertNotIn("s3cret", "\n".join(http.conn.iterdump()))

    def test_retries_when_busy(self):
        answers = iter([(503, {"Retry-After": "7"}, b""), {"ok": 1}])
        waits = []
        http, _ = client({"example": lambda q: next(answers)}, waits)
        self.assertEqual(http.get_json("https://example.org/a"), {"ok": 1})
        self.assertGreaterEqual(max(waits), 7)

    def test_errors(self):
        http, _ = client({"example": (401, {}, b"")})
        with self.assertRaises(SourceError):
            http.get_json("https://example.org/a")
        http, _ = client({})
        self.assertIsNone(http.get_json("https://example.org/missing"))


class ListenBrainzTests(unittest.TestCase):
    def test_similar_artists_and_albums(self):
        http, _ = client({
            "similar-artists": [{"name": "B", "artist_mbid": "b", "score": 50},
                                {"name": "A", "artist_mbid": "a", "score": 200}],
            "top-release-groups-for-artist/a": [
                {"release_group": {"name": "Single", "type": "Single"}},
                {"release_group": {"name": "Record", "type": "Album"}}],
        })
        source = ListenBrainz(http)
        self.assertEqual(source.similar_artists("x"), [("A", "a", 1.0), ("B", "b", 0.25)])
        self.assertEqual(source.top_albums("a"), ["Record"])


class FailureGuardTests(unittest.TestCase):
    def test_skips_a_failure_but_stops_when_they_pile_up(self):
        guard = FailureGuard(limit=2)
        with guard.item():
            raise SourceError("busy")
        with guard.item():
            pass
        with guard.item():
            raise SourceError("busy")
        with self.assertRaises(SourceError), guard.item():
            raise SourceError("busy")


class DiscogsTests(unittest.TestCase):
    def test_offer_uses_cheapest_album_pressing(self):
        def version(number, text, released, owners):
            return {"id": number, "format": text, "released": released,
                    "stats": {"community": {"in_collection": owners}}}

        http, transport = client({
            "database/search": {"results": [{"id": 9}]},
            "masters/9/versions": {"versions": [
                version(1, "LP, Album", "1977", 100),
                version(2, "LP, Album, RE, 180", "2020", 50),
                version(3, '7", Single', "1977", 500),
                version(4, "LP, Album, Unofficial", "2021", 900),
            ]},
            "marketplace/stats/1": {"lowest_price": {"value": 40.0}, "num_for_sale": 3},
            "marketplace/stats/2": {"lowest_price": {"value": 22.5}, "num_for_sale": 5},
            "price_suggestions/2": {"Very Good Plus (VG+)": {"value": 24.204}},
            "releases/1": {"community": {"rating": {"average": 4.6, "count": 900}}},
        })
        offer = Discogs(http, "tok").album_offer("Band", "Record", 1977)
        self.assertEqual((offer["lowest"], offer["release_id"], offer["rating"]), (22.5, 2, 4.6))
        self.assertEqual(sorted(p["release_id"] for p in offer["pressings"]), [1, 2])
        suggested = {p["release_id"]: p["suggested"] for p in offer["pressings"]}
        self.assertEqual(suggested, {1: {}, 2: {"vg_plus": 24.2}})
        self.assertEqual(transport.calls[0][1]["Authorization"], "Discogs token=tok")

    def test_master_is_the_album_not_the_single(self):
        def result(number, formats, owners, title="Band - Record"):
            return {"id": number, "title": title, "format": formats,
                    "community": {"have": owners}}

        http, _ = client({"database/search": {"results": [
            result(1, ["Vinyl", '7"', "Single"], 900),
            result(2, ["Vinyl", "LP", "Album"], 500),
            result(3, ["Vinyl", "LP", "Album"], 20),
            result(4, ["Vinyl", "LP", "Album"], 999, "Band - Other Songs"),
        ]}})
        self.assertEqual(Discogs(http, "tok").find_master("Band", "Record"), 2)

    def test_pressing_tags(self):
        self.assertEqual(pressing_tags({"format": "LP, RE, Red, 180", "released": "2019"}, 1977),
                         ["reissue", "colored", "180g"])
        self.assertEqual(pressing_tags({"format": "LP, Album", "released": "1977"}, 1977),
                         ["original"])


if __name__ == "__main__":
    unittest.main()
