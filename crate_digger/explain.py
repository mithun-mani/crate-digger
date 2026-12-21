"""Plain language reasons for each recommendation, built from stored signals."""

from __future__ import annotations


def _times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


def _ago(days: int) -> str:
    if days < 14:
        return "in the last two weeks"
    if days < 60:
        return f"{days // 7} weeks ago"
    if days < 730:
        return f"{days // 30} months ago"
    return f"{days // 365} years ago"


def _history(signals: dict) -> list[str]:
    heard, total = signals["tracks_heard"], signals.get("track_count")
    of_total = f"{min(heard, total)} of its {total} tracks" if total else \
        f"{heard} of its tracks" if heard > 1 else "one of its tracks"
    finished = round(100 * signals["finished"] / signals["plays"])
    lines = [f"You played {of_total} for {signals['plays']} plays in total "
             f"and finished {finished}% of them."]
    if signals["front_to_back"]:
        lines.append(f"You listened to it front to back {_times(signals['front_to_back'])}.")
    if signals["most_played_count"] >= 5:
        lines.append(f"Your favorite is \"{signals['most_played_track']}\" "
                     f"({signals['most_played_count']} plays).")
    lines.append(f"Last played {_ago(signals['days_since_played'])}.")
    return lines


def _discovery(signals: dict) -> list[str]:
    source = signals["source_artist"]
    if signals["similarity"] >= 1:
        lines = [f"You have not really played this one, but you listen to {source} a lot."]
    else:
        lines = [f"New to you: recommended because listeners link this artist with {source}, "
                 "who you play a lot."]
    if signals.get("shared_genres"):
        lines.append(f"It fits your taste for {', '.join(signals['shared_genres'])}.")
    return lines


def explain(kind: str, signals: dict) -> str:
    lines = _history(signals) if kind == "history" else _discovery(signals)
    if signals.get("artist_spins"):
        lines.append(f"You have played records by this artist on your turntable "
                     f"{_times(signals['artist_spins'])}.")
    if signals.get("rating") and signals.get("rating_votes", 0) >= 5:
        lines.append(f"Rated {signals['rating']:.1f} of 5 by "
                     f"{signals['rating_votes']} {signals.get('rating_source', '')} users.")
    return " ".join(lines)
