import tempfile
import unittest

from crate_digger import export
from crate_digger.covers import CoverCache
from crate_digger.db import upsert_album

from .support import History

MBID = "12345678-1234-1234-1234-123456789abc"


class ExportTests(unittest.TestCase):
    def test_single_file_with_covers_and_no_outside_links(self):
        history = History()
        history.album('Bad <script>"Name"', "Band")
        conn = history.match()
        upsert_album(conn, "Band", 'Bad <script>"Name"', mbid=MBID)
        from crate_digger import ranking
        ranking.rebuild(conn)
        with tempfile.TemporaryDirectory() as folder:
            covers = CoverCache(folder, "test", lambda url, headers: (200, {}, b"jpegbytes"))
            page = export.build(conn, covers, today="today")
        self.assertIn("data:image/jpeg;base64,", page)
        self.assertNotIn("<script>\"Name", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertIn('id="v-artists"', page)


if __name__ == "__main__":
    unittest.main()
