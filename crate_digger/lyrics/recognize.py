"""Identify what is playing from a short audio clip.

To add another service, write a class with the same `identify` method.
"""

from __future__ import annotations

import asyncio

from ..sources.http import use_system_certificates


class RecognizerUnavailable(Exception):
    pass


def preload() -> None:
    """Import the library ahead of time. Opens no connection."""
    use_system_certificates()
    try:
        import shazamio  # noqa: F401
    except ImportError as error:
        raise RecognizerUnavailable("shazamio is not installed") from error


class ShazamRecognizer:
    """Uses shazamio, an unofficial client for Shazam. Free, but may break."""

    def __init__(self):
        use_system_certificates()  # must run before the library is imported
        try:
            from shazamio import Shazam
        except ImportError as error:
            raise RecognizerUnavailable(
                "Track identification needs the optional package. Install it with: "
                "pip install -e '.[lyrics]'"
            ) from error
        self._shazam = Shazam

    def identify(self, wav: bytes) -> dict | None:
        async def run():
            shazam = self._shazam()
            try:
                return await shazam.recognize(wav)
            finally:
                if hasattr(shazam, "close"):  # not in older releases
                    await shazam.close()

        return parse_shazam(asyncio.run(run()))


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
        "art": images.get("coverarthq") or images.get("coverart"),
        "title": track.get("title", ""),
        "artist": track.get("subtitle", ""),
        "album": album,
        # Position in the song at the start of the clip.
        "offset": float(matches[0].get("offset", 0)),
        # How much faster (+) or slower (-) the record runs than the reference.
        "speed": float(matches[0].get("timeskew", 0)),
    }
