import json
import tempfile
import time
import unittest
from pathlib import Path

from crate_digger import budget, db, demo, library, ranking, storelist, turntable, wishlist
from crate_digger.config import Config
from crate_digger.web.jobs import Job

from .support import History


def priced_history(*albums):
    """albums: (title, artist, lowest, vg_plus)"""
    history = History()
    for title, artist, *_ in albums:
        history.album(title, artist)
    conn = history.match()
    for title, _, lowest, vg_plus in albums:
        pressing = {"release_id": 1, "lowest": lowest, "tags": ["original"],
                    "suggested": {"vg_plus": vg_plus} if vg_plus else {}}
        conn.execute("INSERT INTO prices VALUES (?, ?, 'USD', 1, 1, ?, 2024, NULL, 0, 0, 0)",
                     (history.album_id(title), lowest, json.dumps([pressing])))
    ranking.rebuild(conn)
    return history, conn


class ConditionTests(unittest.TestCase):
    def test_vg_plus_basis_changes_price_order_and_filter(self):
        _, conn = priced_history(("Worn", "A", 5, 40), ("Fair", "B", 20, 25), ("None", "C", 9, None))

        def titles(**options):
            return [p["title"] for p in ranking.recommendations(conn, sort="price", **options)]

        self.assertEqual(titles(), ["Worn", "None", "Fair"])
        self.assertEqual(titles(basis="vg_plus"), ["Fair", "Worn", "None"])
        self.assertEqual(titles(basis="vg_plus", max_price=30), ["Fair"])


class BarelyPlayedTests(unittest.TestCase):
    def test_filters_albums_hardly_heard(self):
        history = History()
        for _ in range(3):
            history.album("Loved", "A")
        history.play("Song 1", "Dabbled", "B")
        conn = history.match()
        ranking.rebuild(conn)

        def titles(kind):
            return [p["title"] for p in ranking.recommendations(conn, kind=kind)]

        self.assertEqual(titles("barely"), ["Dabbled"])
        self.assertEqual(titles("explore"), ["Dabbled"])
        self.assertEqual(sorted(titles("history")), ["Dabbled", "Loved"])
        with self.assertRaises(ValueError):
            titles("nonsense")


class StoreListTests(unittest.TestCase):
    def test_picks_classics_and_artists(self):
        history, conn = priced_history(("Zed", "The Animals", 3, 12), ("Mid", "Beck", 30, None),
                                       ("Own", "Cake", 2, None))
        library.set_mark(conn, history.album_id("Own"), "owned")
        wishlist.save(conn, history.album_id("Mid"))
        found = storelist.build(conn, {"Boston|Boston": {"typical": 4.0}})
        picks = [a for a in found["albums"] if a["source"] == "picks"]
        self.assertEqual([(a["title"], a["wished"], a["fair"]) for a in picks],
                         [("Mid", True, None), ("Zed", False, 12)])
        boston = next(a for a in found["albums"] if a["title"] == "Boston")
        self.assertEqual((boston["source"], boston["online"]), ("staple", 4.0))
        self.assertEqual(found["artists"], ["The Animals", "Beck", "Cake"])


class BudgetTests(unittest.TestCase):
    def test_best_fit_stays_within_budget(self):
        _, conn = priced_history(("Big", "A", 60, None), ("One", "B", 30, None),
                                 ("Two", "C", 30, None))
        result = budget.best_set(conn, 60)
        self.assertEqual(sorted(p["title"] for p in result["albums"]), ["One", "Two"])
        self.assertEqual((result["total"], result["left"]), (60, 0))
        self.assertEqual(budget.best_set(conn, 10)["albums"], [])
        self.assertEqual(len(budget.best_set(conn, 200, max_price=40)["albums"]), 2)
        with self.assertRaises(ValueError):
            budget.best_set(conn, -1)


class WishlistTests(unittest.TestCase):
    def test_target_and_history(self):
        history, conn = priced_history(("Record", "A", 18, 30))
        album_id = history.album_id("Record")
        wishlist.save(conn, album_id, 20)
        for when, price in ((1, 25), (2, 18)):
            conn.execute("INSERT INTO price_history VALUES (?, ?, ?, NULL, 'USD')",
                         (album_id, when, price))
        item = wishlist.items(conn)[0]
        self.assertEqual((item["reached"], item["change"], item["vg_plus"]), (True, -7, 30))
        wishlist.save(conn, album_id, 10)
        self.assertFalse(wishlist.items(conn)[0]["reached"])
        wishlist.remove(conn, album_id)
        self.assertEqual(wishlist.items(conn), [])


class TurntableTests(unittest.TestCase):
    def test_spin_boosts_the_artist_without_marking_owned(self):
        history, conn = priced_history(("Played", "A", 10, None), ("Other", "A", 10, None))
        before = {p["title"]: p["taste"] for p in ranking.recommendations(conn)}
        album_id = history.album_id("Played")
        self.assertTrue(turntable.log_spin(conn, album_id, now=1000))
        self.assertFalse(turntable.log_spin(conn, album_id, now=2000))
        ranking.rebuild(conn)
        picks = ranking.recommendations(conn)
        self.assertEqual(sorted(p["title"] for p in picks), ["Other", "Played"])
        self.assertFalse(any(p["owned"] for p in picks))
        for pick in picks:
            self.assertEqual(pick["taste"], min(100, before[pick["title"]] + 1))
            self.assertIn("turntable once", pick["explanation"])


class JobTests(unittest.TestCase):
    def test_imports_in_the_background_and_reports_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "crate.db")
            demo.build(db.connect(path), Path(folder, "history"))
            job = Job(path, Config())
            job.start([], str(Path(folder, "history")))
            job.thread.join(30)
            self.assertIsNone(job.status()["error"])
            job.start([], str(Path(folder, "nowhere")))
            job.thread.join(30)
            self.assertIn("No Streaming_History", job.status()["error"])
            with self.assertRaises(ValueError):
                job.start(["rm -rf"])


if __name__ == "__main__":
    unittest.main()


class CoverIdTests(unittest.TestCase):
    def test_owned_albums_get_cover_ids(self):
        from crate_digger import library, db
        conn = db.connect(":memory:")
        library.mark_discogs_owned(conn, [("Band", "Record")])

        class Fake:
            def find_release_group(self, artist, title):
                return {"mbid": "m-1", "primary": "Album"}

        self.assertEqual(library.find_cover_ids(conn, Fake(), lambda *_: None), 1)
        self.assertEqual(conn.execute("SELECT mbid FROM albums").fetchone()[0], "m-1")
