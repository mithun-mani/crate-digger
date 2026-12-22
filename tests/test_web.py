import hashlib
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from crate_digger import db, demo
from crate_digger.config import Config
from crate_digger.lyrics import lrc, recognize
from crate_digger.web.server import App, LocalServer, make_handler

from .support import FakeTransport


class FakeRecognizer:
    def identify(self, wav):
        return {"title": "Song", "artist": "Band", "offset": 12.0, "speed": 0.0,
                "art": "https://is1-ssl.mzstatic.com/a.jpg"}


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        path = Path(cls.folder.name, "crate.db")
        conn = db.connect(path)
        demo.build(conn, Path(cls.folder.name, "history"))
        conn.close()
        transport = FakeTransport({"mzstatic.com": (200, {}, b"art"), "lrclib.net/api/search": [
            {"trackName": "Song", "artistName": "Band", "syncedLyrics": "[00:01.00]Hello"}]})
        app = App(path, Config(), recognizer_factory=FakeRecognizer, transport=transport)
        cls.server = LocalServer(("127.0.0.1", 0), make_handler(app))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.folder.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(conn.close)
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        content = response.read()
        is_json = response.headers["Content-Type"].startswith("application/json")
        return response.status, json.loads(content) if is_json else content

    def test_pages_and_picks(self):
        self.assertIn(b"crate-digger", self.request("GET", "/")[1])
        picks = self.request("GET", "/api/recommendations?sort=price&max_price=30")[1]
        prices = [p["price"] for p in picks]
        self.assertEqual(prices, sorted(prices))
        self.assertTrue(all(p["sample_price"] for p in picks))

    def test_marking_needs_the_custom_header(self):
        album_id = self.request("GET", "/api/recommendations")[1][0]["album_id"]
        body = json.dumps({"album_id": album_id, "mark": "hidden"})
        self.assertEqual(self.request("POST", "/api/mark", body)[0], 403)
        self.assertEqual(self.request("POST", "/api/mark", body, {"X-Crate": "1"})[0], 200)
        left = self.request("GET", "/api/recommendations")[1]
        self.assertNotIn(album_id, [p["album_id"] for p in left])

    def test_rejects_other_hosts_and_path_traversal(self):
        self.assertEqual(self.request("GET", "/", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("GET", "/../server.py")[0], 404)

    def test_profile(self):
        data = self.request("GET", "/api/profile")[1]
        self.assertIn("owned", data["summary"])
        listened = self.request("GET", "/api/listening?sort=plays")[1]
        self.assertTrue(listened)
        plays = [a["plays"] for a in listened]
        self.assertEqual(plays, sorted(plays, reverse=True))
        first = listened[0]
        tracks = self.request("GET", f"/api/played-tracks?album_id={first['album_id']}")[1]
        self.assertTrue(tracks)
        self.assertEqual(self.request("GET", "/api/listening?sort=nope")[0], 400)
        found = self.request("GET", f"/api/listening?q={first['artist'].split()[0]}")[1]
        self.assertIn(first["album_id"], [a["album_id"] for a in found])

    def test_bad_input(self):
        self.assertEqual(self.request("GET", "/api/recommendations?sort=nope")[0], 400)

    def test_lyrics_flow(self):
        records = self.request("GET", "/api/records")[1]
        tracks = self.request("GET", f"/api/tracklist?album_id={records[0]['album_id']}")[1]["tracks"]
        self.assertGreater(len(tracks), 3)
        match = self.request("POST", "/api/identify", b"RIFF", {"X-Crate": "1"})[1]["match"]
        self.assertEqual(match["offset"], 12.0)
        self.assertEqual(match["cover"], "s" + hashlib.sha1(b"https://is1-ssl.mzstatic.com/a.jpg").hexdigest()[:16])
        self.assertIsNone(self.request("GET", "/api/cover/s0123456789abcdef")[0] == 200 or None)
        lyrics = self.request("GET", "/api/lyrics?artist=Band&title=Song")[1]
        self.assertEqual(lyrics["lines"], [{"time": 1.0, "text": "Hello"}])


class LyricsParsingTests(unittest.TestCase):
    def test_lrc(self):
        lines = lrc.parse("[offset:500]\n[ar:Band]\n[00:10.50][01:00.00]Chorus\n[00:02.00]Start")
        self.assertEqual([(l["time"], l["text"]) for l in lines],
                         [(1.5, "Start"), (10.0, "Chorus"), (59.5, "Chorus")])

    def test_shazam_answer(self):
        answer = {"track": {"title": "T", "subtitle": "A", "sections": [
            {"metadata": [{"title": "Album", "text": "R"}]}]},
            "matches": [{"offset": 31.2, "timeskew": 0.01}]}
        self.assertEqual(recognize.parse_shazam(answer),
                         {"title": "T", "artist": "A", "album": "R", "art": None, "offset": 31.2, "speed": 0.01})
        self.assertIsNone(recognize.parse_shazam({"matches": []}))


if __name__ == "__main__":
    unittest.main()
