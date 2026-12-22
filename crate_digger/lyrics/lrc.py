"""Parse LRC timestamped lyrics."""

from __future__ import annotations

import re

_STAMP = re.compile(r"\[(\d{1,3}):(\d{2}(?:[.:]\d{1,3})?)\]")
_OFFSET = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)


def parse(text: str) -> list[dict]:
    """Return [{"time": seconds, "text": line}] in time order."""
    found = _OFFSET.search(text or "")
    # A positive LRC offset means the lyrics should appear sooner.
    shift = int(found.group(1)) / 1000 if found else 0.0
    lines = []
    for raw in (text or "").splitlines():
        stamps = []
        position = 0
        while match := _STAMP.match(raw, position):
            minutes, seconds = match.groups()
            stamps.append(int(minutes) * 60 + float(seconds.replace(":", ".")))
            position = match.end()
        words = raw[position:].strip()
        lines += [{"time": round(max(0.0, t - shift), 3), "text": words} for t in stamps]
    return sorted(lines, key=lambda line: line["time"])
