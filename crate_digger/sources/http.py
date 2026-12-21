"""Small cached, rate limited JSON client built on the standard library."""

from __future__ import annotations

import functools
import json
import os
import random
import sqlite3
import ssl
import time
import urllib.error
from contextlib import contextmanager

import urllib.parse
import urllib.request

DAY = 86_400.0
_SECRET_PARAMS = {"token"}

# Seconds between requests, kept under each service's published or advised limit.
_INTERVALS = {
    "musicbrainz.org": 1.1,
    "api.discogs.com": 1.1,
    "api.listenbrainz.org": 0.5,
    "labs.api.listenbrainz.org": 1.0,
    "lrclib.net": 0.3,
}


class SourceError(Exception):
    """A service could not be reached or refused the request."""


_SYSTEM_BUNDLE = "/etc/ssl/cert.pem"


def use_system_certificates() -> None:
    """Python from python.org on macOS can ship without CA certificates.

    Points OpenSSL at the system bundle in that case. Verification stays on.
    """
    if not ssl.create_default_context().cert_store_stats()["x509_ca"] \
            and os.path.exists(_SYSTEM_BUNDLE):
        os.environ.setdefault("SSL_CERT_FILE", _SYSTEM_BUNDLE)


@functools.cache
def _ssl_context() -> ssl.SSLContext:
    use_system_certificates()
    return ssl.create_default_context()


def prune_cache(conn: sqlite3.Connection) -> None:
    """Drop saved answers too old for any caller to accept."""
    conn.execute("DELETE FROM http_cache WHERE fetched_at < ?", (time.time() - 30 * DAY,))
    conn.commit()


class FailureGuard:
    """Skip an item that fails, but give up if a service keeps failing."""

    def __init__(self, progress=lambda message: None, limit: int = 4):
        self.progress = progress
        self.limit = limit
        self.failures = 0

    @contextmanager
    def item(self):
        try:
            yield
        except SourceError as error:
            self.failures += 1
            if self.failures >= self.limit:
                raise
            self.progress(f"  skipped for now ({error}). Run again later to retry.")
        else:
            self.failures = 0


def urllib_transport(url: str, headers: dict) -> tuple[int, dict, bytes]:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30, context=_ssl_context()) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        raise SourceError(f"Could not reach {urllib.parse.urlsplit(url).netloc}: {error}") from error


class Http:
    def __init__(self, conn: sqlite3.Connection, user_agent: str,
                 transport=urllib_transport, sleep=time.sleep):
        self.conn = conn
        self.user_agent = user_agent
        self.transport = transport
        self.sleep = sleep
        self._last: dict[str, float] = {}

    def get_json(self, url: str, params: dict | None = None, *,
                 headers: dict | None = None, max_age: float = 30 * DAY,
                 cache_missing: bool = True):
        """Return parsed JSON, or None if the service says it does not exist."""
        params = {k: v for k, v in (params or {}).items() if v is not None}
        full = f"{url}?{urllib.parse.urlencode(params)}" if params else url
        public = {k: v for k, v in params.items() if k not in _SECRET_PARAMS}
        cache_key = f"{url}?{urllib.parse.urlencode(sorted(public.items()))}"
        row = self.conn.execute(
            "SELECT body, fetched_at FROM http_cache WHERE url = ?", (cache_key,)
        ).fetchone()
        if row and time.time() - row["fetched_at"] < max_age:
            return None if row["body"] is None else json.loads(row["body"])

        host = urllib.parse.urlsplit(url).netloc
        send = {"User-Agent": self.user_agent, "Accept": "application/json", **(headers or {})}
        for attempt in range(6):
            self._throttle(host)
            status, response_headers, body = self.transport(full, send)
            if status not in (429, 502, 503):
                break
            retry_after = {k.lower(): v for k, v in response_headers.items()}.get("retry-after", "")
            wait = float(retry_after) if retry_after.isdigit() else min(30.0, 2.0 ** (attempt + 1))
            self.sleep(wait * (1 + random.random() * 0.3))
        if status == 404:
            if cache_missing:
                self._store(cache_key, None)
            return None
        if status != 200:
            hint = " (check the API key or token)" if status in (401, 403) else ""
            raise SourceError(f"{host} answered HTTP {status}{hint}")
        try:
            data = json.loads(body)
        except ValueError as error:
            raise SourceError(f"{host} returned something that is not JSON") from error
        self._store(cache_key, body.decode("utf-8"))
        return data

    def _throttle(self, host: str) -> None:
        wait = self._last.get(host, 0) + _INTERVALS.get(host, 0.5) - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        self._last[host] = time.monotonic()

    def _store(self, cache_key: str, body: str | None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO http_cache (url, body, fetched_at) VALUES (?, ?, ?)",
            (cache_key, body, time.time()),
        )
        self.conn.commit()
