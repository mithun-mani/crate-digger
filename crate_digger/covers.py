"""Cover art, downloaded once from the Cover Art Archive and kept on disk.

One file per album, shared by the real and sample libraries. The folder is held
under a size limit by dropping the covers that were shown longest ago.
"""

from __future__ import annotations

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .sources.http import SourceError, urllib_transport

_MBID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_URL = "https://coverartarchive.org/release-group/{}/front-250"
_DISCOGS_ID = re.compile(r"d\d+")  # classics use the art Discogs sent with prices
_DISCOGS_HOST = "https://i.discogs.com/"
MAX_BYTES = 100 * 1024 * 1024  # thousands of covers at about 30 KB each
RETRY_MISSING_AFTER = 30 * 86_400  # art may have been added since
ABANDONED_AFTER = 3600  # a half written file this old will never be finished


def cover_folder(db_path: str | Path) -> Path:
    parent = Path(db_path).parent
    return (parent.parent if parent.name == "demo" else parent) / "covers"


def image_type(data: bytes) -> str:
    return "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"


class CoverCache:
    def __init__(self, folder: str | Path, user_agent: str, transport=urllib_transport,
                 max_bytes: int = MAX_BYTES, lookup=lambda cover_id: None):
        self.lookup = lookup  # image address for a Discogs cover id
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._downloads: dict[str, threading.Lock] = {}
        self.folder = Path(folder)
        self.user_agent = user_agent
        self.transport = transport

    def get(self, mbid: str) -> bytes | None:
        """The image, or None if there is none or it cannot be fetched now."""
        if not (_MBID.fullmatch(mbid) or _DISCOGS_ID.fullmatch(mbid)):
            return None
        with self._lock:
            download = self._downloads.setdefault(mbid, threading.Lock())
        with download:  # the page and the prefetch may ask at the same moment
            return self._get(mbid)

    def _get(self, mbid: str) -> bytes | None:
        image, missing = self.folder / f"{mbid}.img", self.folder / f"{mbid}.none"
        try:
            data = image.read_bytes()
            os.utime(image)  # remember it was used, for cleanup
            return data
        except FileNotFoundError:
            pass
        if missing.exists() and time.time() - missing.stat().st_mtime < RETRY_MISSING_AFTER:
            return None
        url = _URL.format(mbid)
        if _DISCOGS_ID.fullmatch(mbid):
            url = self.lookup(mbid)
            if not (url or "").startswith(_DISCOGS_HOST):
                return None
        try:
            status, _, body = self.transport(url, {"User-Agent": self.user_agent})
        except SourceError:
            return None
        self.folder.mkdir(parents=True, exist_ok=True)
        if status == 404:
            missing.touch()
        if status != 200 or not body:
            return None
        partial = image.with_suffix(f".{os.getpid()}-{threading.get_ident()}")
        partial.write_bytes(body)
        partial.replace(image)
        missing.unlink(missing_ok=True)
        return body

    def cleanup(self) -> int:
        """Remove leftovers, then the least recently shown covers over the limit."""
        if not self.folder.is_dir():
            return 0
        removed, kept, now = 0, [], time.time()
        for path in self.folder.iterdir():
            try:
                info = path.stat()
                age = now - info.st_mtime
                if path.suffix == ".img":
                    kept.append((info.st_mtime, info.st_size, path))
                elif age > (RETRY_MISSING_AFTER if path.suffix == ".none" else ABANDONED_AFTER):
                    path.unlink()
                    removed += 1
            except FileNotFoundError:
                continue
        total = sum(size for _, size, _ in kept)
        for _, size, path in sorted(kept):
            if total <= self.max_bytes:
                break
            path.unlink(missing_ok=True)
            total -= size
            removed += 1
        return removed

    def prefetch(self, mbids: list[str]) -> None:
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.get, dict.fromkeys(mbids)))
        self.cleanup()
