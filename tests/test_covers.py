import os
import tempfile
import unittest
from pathlib import Path

from crate_digger.covers import CoverCache, cover_folder

MBID = "12345678-1234-1234-1234-123456789abc"


class CoverTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.calls = folder.name, []

    def cache(self, status, body=b""):
        def transport(url, headers):
            self.calls.append(url)
            return status, {}, body
        return CoverCache(self.folder, "test", transport)

    def test_downloads_once(self):
        cache = self.cache(200, b"jpeg")
        self.assertEqual([cache.get(MBID), cache.get(MBID)], [b"jpeg", b"jpeg"])
        self.assertEqual(len(self.calls), 1)

    def test_remembers_missing_but_retries_errors(self):
        for status, expected_calls in ((500, 2), (404, 1)):
            self.calls.clear()
            cache = self.cache(status)
            cache.get(MBID)
            cache.get(MBID)
            self.assertEqual(len(self.calls), expected_calls)

    def test_cleanup_keeps_the_recently_shown_within_the_limit(self):
        cache = self.cache(200, b"x" * 10)
        cache.max_bytes = 25
        ids = [MBID[:-1] + digit for digit in "123"]
        for age, mbid in zip((300, 200, 100), ids):
            cache.get(mbid)
            stamp = 2_000_000_000 - age
            os.utime(Path(self.folder, f"{mbid}.img"), (stamp, stamp))
        leftover = Path(self.folder, f"{MBID}.99-1")
        leftover.touch()
        os.utime(leftover, (0, 0))
        self.assertEqual(cache.cleanup(), 2)
        self.assertEqual(sorted(p.name for p in Path(self.folder).iterdir()),
                         [f"{ids[1]}.img", f"{ids[2]}.img"])

    def test_sample_library_shares_the_real_folder(self):
        self.assertEqual(cover_folder("data/demo/crate.db"), cover_folder("data/crate.db"))

    def test_discogs_art_only_from_discogs(self):
        cache = self.cache(200, b"art")
        cache.lookup = {"d1": "https://i.discogs.com/x.jpg", "d2": "https://evil.example/x"}.get
        self.assertEqual([cache.get("d1"), cache.get("d2"), cache.get("d3")], [b"art", None, None])
        self.assertEqual(self.calls, ["https://i.discogs.com/x.jpg"])

    def test_only_accepts_ids(self):
        self.assertIsNone(self.cache(200, b"x").get("../../config.toml"))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
