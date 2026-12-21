import json
import unittest

from crate_digger import classics, library
from crate_digger.db import upsert_album

from .support import History


class ClassicsTests(unittest.TestCase):
    def setUp(self):
        self.history = History()
        self.history.album("Record")
        self.conn = self.history.match()
        self.conn.execute("UPDATE albums SET genres = ?", (json.dumps(["jazz"]),))

    def test_list_is_well_formed(self):
        names = [(c["artist"], c["title"]) for c in classics.CLASSICS]
        self.assertEqual(len(names), len(set(names)))
        for classic in classics.CLASSICS:
            self.assertTrue(set(classic["families"]) <= set(classics._FAMILY_WORDS), classic)

    def test_follows_taste_and_keeps_staples_separate(self):
        found = classics.suggest(self.conn)
        for_you = {c["title"] for c in found["for_you"]}
        staples = {c["title"] for c in found["staples"]}
        self.assertIn("Time Out", for_you)
        self.assertNotIn("Boston", for_you)
        self.assertIn("Boston", staples | for_you)
        self.assertFalse(for_you & staples)

    def test_leaves_out_owned(self):
        library.set_mark(self.conn, upsert_album(self.conn, "The Dave Brubeck Quartet", "Time Out"),
                         "owned")
        titles = [c["title"] for group in classics.suggest(self.conn).values() for c in group]
        self.assertNotIn("Time Out", titles)

    def test_works_without_any_genres(self):
        self.conn.execute("UPDATE albums SET genres = '[]'")
        found = classics.suggest(self.conn)
        self.assertEqual(found["for_you"], [])
        self.assertTrue(found["staples"])


if __name__ == "__main__":
    unittest.main()
