"""Identify what is playing from a short audio clip.

To add another service, write a class with the same `identify` method.
"""

from __future__ import annotations

import asyncio
import threading

from ..sources.http import use_system_certificates

# The service usually answers in under a second, but some requests stall for
# half a minute. Give up early: the page simply tries again.
TIMEOUT_SECONDS = 8.0


class RecognizerUnavailable(Exception):
    pass


class RecognizerSlow(Exception):
    pass


class ShazamRecognizer:
    """Uses shazamio, an unofficial client for Shazam. Free, but may break.

    One connection is kept open on a background thread, so each clip skips the
    cost of connecting again.
    """

    def __init__(self):
        use_system_certificates()  # must run before the library is imported
        try:
            from shazamio import Shazam
        except ImportError as error:
            raise RecognizerUnavailable(
                "Track identification needs the optional package. Install it with: "
                "pip install -e '.[lyrics]'"
            ) from error
        self._client = Shazam()
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()

    def identify(self, wav: bytes) -> dict | None:
        async def run():
            return await asyncio.wait_for(self._client.recognize(wav), TIMEOUT_SECONDS)

        future = asyncio.run_coroutine_threadsafe(run(), self._loop)
        try:
            return parse_shazam(future.result(TIMEOUT_SECONDS + 2))
        except (TimeoutError, asyncio.TimeoutError) as error:
            future.cancel()
            raise RecognizerSlow("Shazam is slow right now") from error


def parse_shazam(result: dict) -> dict | None:
    track = result.get("track")
    matches = result.get("matches") or []
    if not track or not matches:
        return None
    album = None
    for section in track.get("sections", []):
        for item in section.get("metadata", []):
            if item.get("title") == "Album":
                album = item.get("text")
    images = track.get("images") or {}
    return {
        "title": track.get("title", ""),
        "artist": track.get("subtitle", ""),
        "album": album,
        "art": images.get("coverarthq") or images.get("coverart"),
        # Position in the song at the start of the clip.
        "offset": float(matches[0].get("offset", 0)),
        # How much faster (+) or slower (-) the record runs than the reference.
        "speed": float(matches[0].get("timeskew", 0)),
    }
