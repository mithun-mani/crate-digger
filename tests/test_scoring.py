import json
import unittest

from crate_digger import library, ranking, scoring

from .support import History


def stats_for(history, title):
    by_id = {s.album_id: s for s in scoring.album_stats(history.match())}
    return by_id[history.album_id(title)]


class ScoringTests(unittest.TestCase):
    def test_front_to_back(self):
        history = History()
        history.album()
        history.album()
        self.assertEqual(stats_for(history, "Record").front_to_back, 2)

    def test_shuffle_and_skips_do_not_count_as_front_to_back(self):
        history = History()
        history.album(shuffle=True)
        for number in range(1, 9):
            history.play(f"Song {number}", end="fwdbtn" if number == 4 else "trackdone",
                         gap=3600 if number == 1 else 0)
        self.assertEqual(stats_for(history, "Record").front_to_back, 0)

    def test_session_gap_breaks_a_run(self):
        history = History()
        for number in range(1, 9):
            history.play(f"Song {number}", gap=900)
        self.assertEqual(stats_for(history, "Record").front_to_back, 0)

    def test_whole_album_beats_one_song_on_repeat(self):
        history = History()
        history.album("Whole")
        history.album("Whole")
        for _ in range(16):
            history.play("Hit", "One Song Wonder", "Other")
        self.assertGreater(stats_for(history, "Whole").score,
                           stats_for(history, "One Song Wonder").score)

    def test_recent_listening_beats_old(self):
        history = History()
        history.album("Old")
        history.play("Filler", "Elsewhere", "Other", gap=1000 * 86_400)
        history.album("New")
        self.assertGreater(stats_for(history, "New").score, stats_for(history, "Old").score)


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.history = History()
        for title, artist in (("Cheap", "A"), ("Dear", "B"), ("Unpriced", "C")):
            self.history.album(title, artist)
        self.conn = self.history.match()
        for title, price, tags in (("Cheap", 15, ["original"]), ("Dear", 60, ["reissue", "180g"])):
            pressings = [{"release_id": 1, "lowest": price, "tags": tags}]
            self.conn.execute(
                "INSERT INTO prices VALUES (?, ?, 'USD', 1, 1, ?, 2024, NULL, 0, 0, 0)",
                (self.history.album_id(title), price, json.dumps(pressings)))
        ranking.rebuild(self.conn)

    def titles(self, **options):
        return [r["title"] for r in ranking.recommendations(self.conn, **options)]

    def test_price_and_value_sorts_put_unpriced_last(self):
        for sort in ("price", "value"):
            self.assertEqual(self.titles(sort=sort), ["Cheap", "Dear", "Unpriced"])

    def test_filters(self):
        self.assertEqual(self.titles(max_price=20), ["Cheap"])
        self.assertEqual(self.titles(pressing="180g"), ["Dear"])
        self.assertEqual(self.titles(genre="polka"), [])

    def test_owned_and_hidden(self):
        library.set_mark(self.conn, self.history.album_id("Cheap"), "owned")
        library.set_mark(self.conn, self.history.album_id("Dear"), "hidden")
        self.assertEqual(self.titles(), ["Unpriced"])
        self.assertEqual(self.titles(owned="only"), ["Cheap"])

    def test_every_pick_is_explained(self):
        for pick in ranking.recommendations(self.conn):
            self.assertIn("front to back", pick["explanation"])


if __name__ == "__main__":
    unittest.main()
