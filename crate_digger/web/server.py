"""A small web server bound to this computer only."""

from __future__ import annotations

import json
import mimetypes
import socketserver
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .. import budget, classics, db, export, library, matching, profile, ranking, storelist, turntable, wishlist
from ..covers import CoverCache, cover_folder, image_type
from ..enrich import save_tracklist
from ..lyrics import lrclib, recognize
from ..sources.http import Http, SourceError
from ..sources.musicbrainz import MusicBrainz
from .jobs import Job

STATIC = Path(__file__).parent / "static"
MAX_BODY = 5 * 1024 * 1024
_LOCAL_HOSTS = {"127.0.0.1", "localhost"}


class NotFound(Exception):
    pass


class App:
    """Request handling, separate from the HTTP plumbing."""

    def __init__(self, db_path, config, recognizer_factory=recognize.ShazamRecognizer,
                 transport=None, demo=False):
        self.demo = demo
        self.job = Job(db_path, config)
        self.db_path = db_path
        self.config = config
        self.recognizer_factory = recognizer_factory
        self.transport = transport
        extra = {"transport": transport} if transport else {}
        self.covers = CoverCache(
            cover_folder(db_path), config.user_agent,
            lookup=lambda cover_id: classics.cover_url(classics.price_file(db_path), cover_id),
            **extra)

    def warm_up_recognizer(self) -> None:
        """Load the identification library now, so the first Listen is not slow."""
        if self.recognizer_factory is not recognize.ShazamRecognizer:
            return
        try:
            recognize.preload()
        except recognize.RecognizerUnavailable:
            pass

    def prefetch_covers(self) -> None:
        conn = db.connect(self.db_path)
        try:
            mbids = [pick["mbid"] for pick in ranking.recommendations(conn, owned="all")
                     if pick["mbid"]]
            mbids += [a["cover"] for a in storelist.build(
                conn, classics.load_prices(classics.price_file(self.db_path)))["albums"]
                if a["cover"]]
        finally:
            conn.close()
        self.covers.prefetch(mbids)

    def _http(self, conn):
        extra = {"transport": self.transport} if self.transport else {}
        return Http(conn, self.config.user_agent, **extra)

    def get(self, conn, path: str, query: dict) -> object:
        if path == "/api/recommendations":
            return ranking.recommendations(
                conn,
                sort=query.get("sort", "best"),
                max_price=float(query["max_price"]) if query.get("max_price") else None,
                genre=query.get("genre") or None,
                decade=int(query["decade"]) if query.get("decade") else None,
                pressing=query.get("pressing") or None,
                owned=query.get("owned", "no"),
                kind=query.get("kind") or None,
                basis=query.get("basis", "lowest"),
            )
        if path == "/api/wishlist":
            return wishlist.items(conn)
        if path == "/api/budget":
            return budget.best_set(
                conn, float(query["budget"]), query.get("basis", "lowest"),
                float(query["max_price"]) if query.get("max_price") else None,
                query.get("kind") or None)
        if path == "/api/store-list":
            return storelist.build(
                conn, classics.load_prices(classics.price_file(self.db_path)))
        if path == "/api/profile":
            return {"summary": profile.summary(conn),
                    "collection": profile.collection(conn, query.get("q", ""))}
        if path == "/api/listening":
            return profile.listening(conn, query.get("sort", "time"), query.get("q", ""),
                                     query.get("owned", "any"))
        if path == "/api/played-tracks":
            return profile.tracks_played(conn, int(query["album_id"]))
        if path == "/api/spins":
            return turntable.recent_spins(conn)
        if path == "/api/job":
            return {**self.job.status(), "demo": self.demo}
        if path == "/api/options":
            return ranking.filter_options(conn)
        if path == "/api/review":
            return matching.review_list(conn)
        if path == "/api/records":
            return [dict(row) for row in conn.execute(
                """
                SELECT a.id AS album_id, a.artist, a.title, a.mbid, EXISTS (
                    SELECT 1 FROM marks k WHERE k.artist_key = a.artist_key
                    AND k.title_key = a.title_key AND k.mark = 'owned') AS owned
                FROM albums a
                WHERE a.mbid IS NOT NULL OR owned
                   OR EXISTS (SELECT 1 FROM tracklists t WHERE t.album_id = a.id)
                ORDER BY owned DESC, a.artist, a.title
                """)]
        if path == "/api/tracklist":
            return self._tracklist(conn, int(query["album_id"]))
        if path == "/api/lyrics":
            return lrclib.find_lyrics(
                self._http(conn), query["artist"], query["title"], query.get("album") or None,
                float(query["duration"]) if query.get("duration") else None)
        raise NotFound(path)

    def _tracklist(self, conn, album_id: int) -> dict:
        """The tracks of a record, and its album id (looked up if not known yet)."""
        album = conn.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
        if album is None:
            raise ValueError("No such album")

        def stored():
            return [dict(row) for row in conn.execute(
                "SELECT position, title, seconds FROM tracklists WHERE album_id = ? "
                "ORDER BY position", (album_id,))]

        mbid, tracks = album["mbid"], stored()
        if tracks:
            return {"tracks": tracks, "mbid": mbid}
        mb = MusicBrainz(self._http(conn))
        if not mbid:
            group = mb.find_release_group(album["artist"], album["title"])
            mbid = group["mbid"] if group and group["primary"] == "Album" else None
            if mbid:
                conn.execute("UPDATE albums SET mbid = ? WHERE id = ?", (mbid, album_id))
        if mbid:
            save_tracklist(conn, album_id, mb.tracklist(mbid))
        conn.commit()
        return {"tracks": stored(), "mbid": mbid}

    def post(self, conn, path: str, body: bytes) -> object:
        if path == "/api/identify":
            match = self.recognizer_factory().identify(body)
            if match:
                match["cover"] = self.covers.store_art(match.pop("art", None))
            return {"match": match}
        data = json.loads(body or b"{}")
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        if path == "/api/wishlist":
            if data.get("remove"):
                wishlist.remove(conn, int(data["album_id"]))
            else:
                target = data.get("target")
                wishlist.save(conn, int(data["album_id"]),
                              None if target in (None, "") else float(target))
            return {"ok": True}
        if path == "/api/spin":
            logged = turntable.log_spin(conn, int(data["album_id"]))
            if logged:
                ranking.rebuild(conn)
            return {"logged": logged}
        if path == "/api/update":
            if self.demo:
                raise ValueError("Updates are off in the sample library. Run: crate serve")
            self.job.start(list(data.get("steps") or []), (data.get("folder") or "").strip() or None)
            return {"ok": True}
        if path == "/api/mark":
            library.set_mark(conn, int(data["album_id"]), data["mark"], bool(data.get("on", True)))
            return {"ok": True}
        if path == "/api/resolve":
            matching.resolve(conn, data["artist_key"], data["album_key"],
                             (data.get("album") or "").strip() or None)
            ranking.rebuild(conn)
            return {"ok": True}
        raise NotFound(path)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # HTTPServer looks up the host name here, which can stall for 30s on macOS.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status: int, content: bytes, content_type: str,
                  cache: str = "no-store", filename: str | None = None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(content)

        def _json(self, status: int, data: object):
            self._send(status, json.dumps(data).encode(), "application/json")

        def _local(self) -> bool:
            """Refuse other host names, which blocks DNS rebinding."""
            return urlsplit("//" + self.headers.get("Host", "")).hostname in _LOCAL_HOSTS

        def _api(self, call):
            conn = db.connect(app.db_path)
            try:
                self._json(200, call(conn))
            except (BrokenPipeError, ConnectionResetError):
                pass   # the page stopped waiting, for example on a reload
            except NotFound:
                self._json(404, {"error": "Not found"})
            except (KeyError, ValueError) as error:
                self._json(400, {"error": f"Bad request: {error}"})
            except recognize.RecognizerUnavailable as error:
                self._json(501, {"error": str(error)})
            except SourceError as error:
                self._json(502, {"error": str(error)})
            except Exception as error:  # show it in the terminal, keep serving
                print(f"Error on {self.path}: {error!r}", file=sys.stderr)
                self._json(500, {"error": "Something went wrong. See the terminal."})
            finally:
                conn.close()

        def _export(self):
            conn = db.connect(app.db_path)
            try:
                page = export.build(
                    conn, app.covers, classics.load_prices(classics.price_file(app.db_path)))
            finally:
                conn.close()
            self._send(200, page.encode(), "text/html; charset=utf-8",
                       filename=f"crate-list-{time.strftime('%Y-%m-%d')}.html")

        def do_GET(self):
            if not self._local():
                return self._json(403, {"error": "Forbidden"})
            url = urlsplit(self.path)
            if url.path == "/api/store-export":
                return self._export()
            if url.path.startswith("/api/cover/"):
                image = app.covers.get(url.path.removeprefix("/api/cover/"))
                if image is None:
                    return self._json(404, {"error": "No cover"})
                return self._send(200, image, image_type(image), "private, max-age=2592000")
            if url.path.startswith("/api/"):
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                return self._api(lambda conn: app.get(conn, url.path, query))
            name = url.path.lstrip("/") or "index.html"
            target = STATIC / name
            if target.parent != STATIC or not target.is_file():
                return self._json(404, {"error": "Not found"})
            kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
            self._send(200, target.read_bytes(), f"{kind}; charset=utf-8")

        def do_POST(self):
            # The custom header cannot be sent cross-site without a preflight,
            # which this server never approves.
            if not self._local() or self.headers.get("X-Crate") != "1":
                return self._json(403, {"error": "Forbidden"})
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= MAX_BODY:
                return self._json(413, {"error": "Too large"})
            body = self.rfile.read(length)
            self._api(lambda conn: app.post(conn, urlsplit(self.path).path, body))

    return Handler


def serve(db_path, config, port: int = 8765, open_browser: bool = True,
          demo: bool = False) -> None:
    app = App(db_path, config, demo=demo)
    server = LocalServer(("127.0.0.1", port), make_handler(app))
    threading.Thread(target=app.prefetch_covers, daemon=True).start()
    threading.Thread(target=app.warm_up_recognizer, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"crate-digger is at {url} (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.3, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    finally:
        server.server_close()
