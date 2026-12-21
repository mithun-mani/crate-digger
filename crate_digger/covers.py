"""Cover art, downloaded once from the Cover Art Archive and kept on disk."""

from __future__ import annotations

import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .sources.http import SourceError, urllib_transport

_MBID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_URL = "https://coverartarchive.org/release-group/{}/front-250"


def image_type(data: bytes) -> str:
    return "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"


class CoverCache:
    def __init__(self, folder: str | Path, user_agent: str, transport=urllib_transport):
        self.folder = Path(folder)
        self.user_agent = user_agent
        self.transport = transport

    def get(self, mbid: str) -> bytes | None:
        """The image, or None if there is none or it cannot be fetched now."""
        if not _MBID.fullmatch(mbid):
            return None
        image, missing = self.folder / f"{mbid}.img", self.folder / f"{mbid}.none"
        if image.is_file():
            return image.read_bytes()
        if missing.exists():
            return None
        try:
            status, _, body = self.transport(_URL.format(mbid), {"User-Agent": self.user_agent})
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
        return body

    def prefetch(self, mbids: list[str]) -> None:
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.get, mbids))
