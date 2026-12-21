import tempfile
import unittest

from crate_digger.covers import CoverCache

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

    def test_only_accepts_ids(self):
        self.assertIsNone(self.cache(200, b"x").get("../../config.toml"))
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
