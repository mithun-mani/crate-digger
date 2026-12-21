"""Helpers for building small histories and faking the outside services."""

import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from crate_digger import db, ingest, matching, synth


class History:
    def __init__(self):
        self.conn = db.connect(":memory:")
        self.when = synth.END - timedelta(days=30)

    def play(self, track, album="Record", artist="Band", *, end="trackdone",
             shuffle=False, gap=0, ms=200_000):
        self.when += timedelta(seconds=ms / 1000 + 1 + gap)
        row, _ = ingest.clean_play(synth._record(
            self.when, ms, track=track, artist=artist, album=album, end=end, shuffle=shuffle))
        self.conn.execute(
            f"INSERT INTO plays ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})", row)

    def album(self, album="Record", artist="Band", tracks=8, **options):
        for number in range(1, tracks + 1):
            self.play(f"Song {number}", album, artist, gap=3600 if number == 1 else 0, **options)

    def match(self):
        matching.match_locally(self.conn)
        return self.conn

    def album_id(self, title):
        return self.conn.execute("SELECT id FROM albums WHERE title = ?", (title,)).fetchone()[0]


class FakeTransport:
    """Answers by URL fragment. Records what was asked for."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        parts = urlsplit(url)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        for fragment, answer in self.routes.items():
            if fragment in parts.netloc + parts.path:
                if callable(answer):
                    answer = answer(query)
                if isinstance(answer, tuple):
                    return answer
                return 200, {}, json.dumps(answer).encode()
        return 404, {}, b"{}"
