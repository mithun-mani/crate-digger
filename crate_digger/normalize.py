"""String cleanup used to compare names across Spotify, MusicBrainz and Discogs."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Words that mark an edition of the same work rather than a different work.
_EDITION = (
    r"(?:re-?master(?:ed)?|deluxe|edition|version|anniversary|expanded|bonus|"
    r"reissue|mono|stereo|explicit|clean|single|radio edit|feat\.?|ft\.?|with )"
)
_BRACKETED = re.compile(rf"\s*[\(\[][^\)\]]*\b{_EDITION}[^\)\]]*[\)\]]", re.IGNORECASE)
_DASHED = re.compile(rf"\s+-\s+[^-]*\b{_EDITION}\b.*$", re.IGNORECASE)


def display_name(name: str) -> str:
    """Drop edition suffixes such as "(Remastered 2011)" but keep the casing."""
    cleaned = _DASHED.sub("", _BRACKETED.sub("", name)).strip()
    return cleaned or name.strip()


def key(name: str) -> str:
    """Comparison key: no editions, accents, punctuation or case."""
    text = unicodedata.normalize("NFKD", display_name(name))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"['\u2019.]", "", text)
    words = re.sub(r"[^\w]+", " ", text).split()
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    # Names made only of symbols would otherwise collapse to an empty key.
    return " ".join(words) or name.strip().casefold()


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, key(a), key(b)).ratio()
