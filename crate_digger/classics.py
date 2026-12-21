"""Dollar bin classics: older albums pressed in huge numbers.

The list is chosen by hand. `check_prices` compares it with what Discogs sellers
ask today, which is a guide to shop bins rather than a promise.

Fields: artist|album|year|families|staple|note
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .normalize import key
from .ranking import is_barely_played
from .scoring import album_stats
from .sources.http import FailureGuard

_RAW = """
Carole King|Tapestry|1971|pop folk|1|Warm, piano-led songwriting
Billy Joel|The Stranger|1977|pop rock|1|Big hooks and story songs
Billy Joel|Glass Houses|1980|rock pop|0|Punchier, leaning toward new wave
Elton John|Goodbye Yellow Brick Road|1973|pop rock|1|Sprawling, theatrical double album
Simon & Garfunkel|Bridge over Troubled Water|1970|folk pop|1|Gentle harmonies, grand title song
Paul Simon|Graceland|1986|pop folk indie|1|South African rhythms, bright guitars
James Taylor|Sweet Baby James|1970|folk|0|Quiet acoustic songwriting
Cat Stevens|Tea for the Tillerman|1970|folk|0|Spare, reflective folk pop
Linda Ronstadt|Heart Like a Wheel|1974|folk rock|0|Country rock with a huge voice
Eagles|Hotel California|1976|rock|1|Seventies California rock
Boston|Boston|1976|rock|1|Stacked guitars, pure arena rock
Peter Frampton|Frampton Comes Alive!|1976|rock|1|The classic live double album
Steve Miller Band|Fly Like an Eagle|1976|rock|0|Breezy, spacey radio rock
Supertramp|Breakfast in America|1979|rock pop|0|Sharp, keyboard-driven pop rock
Foreigner|4|1981|rock|0|Glossy early eighties rock
Bruce Springsteen|Born in the U.S.A.|1984|rock|1|Anthems with synths
Dire Straits|Brothers in Arms|1985|rock|0|Clean guitar, slow burning songs
Electric Light Orchestra|A New World Record|1976|rock pop|0|Orchestral pop with big choruses
Electric Light Orchestra|Out of the Blue|1977|rock pop electronic|0|Lush, spacey double album
The Cars|The Cars|1978|indie rock pop|1|Tight new wave guitar pop
Blondie|Parallel Lines|1978|indie pop rock|1|New wave, punk and disco together
The B-52's|The B-52's|1979|indie pop|0|Wiry, playful party music
The Police|Synchronicity|1983|indie rock pop|1|Tense, polished new wave
Men at Work|Business as Usual|1981|indie pop|0|Hooky, offbeat new wave
a-ha|Hunting High and Low|1985|pop electronic|0|Soaring synth pop
Cyndi Lauper|She's So Unusual|1983|pop indie|1|Bright, eccentric eighties pop
Culture Club|Colour by Numbers|1983|pop soul|0|Soulful new pop
Daryl Hall & John Oates|Private Eyes|1981|pop soul|0|Blue-eyed soul and crisp hooks
Huey Lewis and the News|Sports|1983|rock pop|0|Cheerful bar band pop
Phil Collins|No Jacket Required|1985|pop|0|Drum machines and horns
Earth, Wind & Fire|That's the Way of the World|1975|soul funk|1|Joyful funk and soul
Earth, Wind & Fire|All 'n All|1977|soul funk jazz|0|Horns, groove and Brazilian touches
Chic|C'est Chic|1978|soul funk electronic|0|The bass lines behind decades of dance music
Donna Summer|Bad Girls|1979|soul electronic pop|1|Disco with rock and synth edges
Various|Saturday Night Fever|1977|soul pop electronic|1|The Bee Gees disco soundtrack found everywhere
Commodores|Commodores|1977|soul funk|0|Smooth ballads and heavy funk
Lionel Richie|Can't Slow Down|1983|pop soul|1|Polished eighties soul pop
Sade|Diamond Life|1984|soul jazz pop|0|Cool, understated soul
George Benson|Breezin'|1976|jazz soul|0|Smooth, melodic guitar jazz
Grover Washington Jr.|Winelight|1980|jazz soul|0|Mellow saxophone grooves
Chuck Mangione|Feels So Good|1977|jazz|1|Easygoing flugelhorn jazz
Herb Alpert & the Tijuana Brass|Whipped Cream & Other Delights|1965|jazz pop|1|The most famous thrift store sleeve
Ramsey Lewis Trio|The In Crowd|1965|jazz soul|0|Live, gospel-tinged piano jazz
The Dave Brubeck Quartet|Time Out|1959|jazz|1|Odd time signatures that still swing
Al Jarreau|Breakin' Away|1981|jazz soul|0|Agile jazz pop vocals
Jean-Michel Jarre|Oxygene|1976|electronic|0|Early all-synthesizer atmospheres
Tomita|Snowflakes Are Dancing|1974|electronic|0|Debussy played on synthesizers
Vangelis|Chariots of Fire|1981|electronic|0|Warm synthesizer score
DJ Jazzy Jeff & The Fresh Prince|He's the DJ, I'm the Rapper|1988|hiphop|0|Friendly golden age hip hop
Tone Loc|Loc-ed After Dark|1989|hiphop|0|Laid back, sample-heavy party rap
"""

CLASSICS = [
    {"artist": artist, "title": title, "year": int(year), "families": families.split(),
     "staple": staple == "1", "note": note}
    for artist, title, year, families, staple, note in (
        line.split("|") for line in _RAW.strip().splitlines())
]

# Discogs entries that a name search gets wrong.
MASTERS = {"Various|Saturday Night Fever": 23443}  # official title differs a lot

# Words in a genre name that place it in one of the families above.
_FAMILY_WORDS = {
    "rock": ("rock", "psychedelic", "grunge"),
    "indie": ("indie", "alternative", "new wave", "punk"),
    "pop": ("pop",),
    "soul": ("soul", "r&b", "disco"),
    "funk": ("funk",),
    "jazz": ("jazz",),
    "electronic": ("electro", "house", "synth", "techno", "dance", "ambient"),
    "hiphop": ("hip hop", "rap"),
    "folk": ("folk", "country", "singer-songwriter", "americana"),
}
CHEAP = 5.0  # a typical listing at or under this counts as dollar bin
FOR_YOU = 20
STAPLES = 15


def families_of(genre: str) -> set[str]:
    return {family for family, words in _FAMILY_WORDS.items()
            if any(word in genre.casefold() for word in words)}


def _taste(conn: sqlite3.Connection, stats) -> dict[str, float]:
    """Share of listening per family, using the genres of the albums played."""
    weight: dict[str, float] = {}
    total = 0.0
    for album in stats:
        row = conn.execute("SELECT genres FROM albums WHERE id = ?", (album.album_id,)).fetchone()
        found = set().union(*(families_of(g) for g in json.loads(row["genres"])), set())
        if found:
            total += album.weighted_plays
        for family in found:
            weight[family] = weight.get(family, 0.0) + album.weighted_plays
    return {family: value / total for family, value in weight.items()}


def price_file(db_path: str | Path) -> Path:
    """One file for the real and sample libraries: the list is the same."""
    parent = Path(db_path).parent
    return (parent.parent if parent.name == "demo" else parent) / "classic_prices.json"


def load_prices(path: str | Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def cover_url(path: str | Path, cover_id: str) -> str | None:
    """The image address for a "d<master id>" cover, from the checked prices."""
    for entry in load_prices(path).values():
        if f"d{entry.get('master_id')}" == cover_id:
            return entry.get("image")
    return None


def _name(classic: dict) -> str:
    return f"{classic['artist']}|{classic['title']}"


def check_prices(discogs, path: str | Path, progress=lambda message: None) -> int:
    """Look up every classic on Discogs. Saved as it goes, so safe to rerun."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    prices, done = load_prices(path), 0
    guard = FailureGuard(progress)
    for number, classic in enumerate(CLASSICS, 1):
        progress(f"[{number}/{len(CLASSICS)}] {classic['artist']}: {classic['title']}")
        with guard.item():
            rate = discogs.going_rate(classic["artist"], classic["title"],
                                      MASTERS.get(_name(classic)))
            prices[_name(classic)] = rate | {"checked_at": time.time(),
                                             "currency": discogs.currency}
            path.write_text(json.dumps(prices, indent=1), encoding="utf-8")
            done += 1
    return done


def suggest(conn: sqlite3.Connection, prices: dict | None = None,
            cheap_only: bool = False) -> dict:
    """{"for_you": [...], "staples": [...]}, each A to Z.

    Skips records that are owned, hidden, or already well known from listening.
    """
    stats = album_stats(conn)
    taste = _taste(conn, stats)
    skip = {(row["artist_key"], row["title_key"]) for row in conn.execute("SELECT * FROM marks")}
    for album in stats:
        if not is_barely_played(album.signals()):
            row = conn.execute("SELECT artist_key, title_key FROM albums WHERE id = ?",
                               (album.album_id,)).fetchone()
            skip.add((row["artist_key"], row["title_key"]))

    def fit(classic):
        # The best matching family counts most; extra matches break ties.
        shares = sorted((taste.get(f, 0.0) for f in classic["families"]), reverse=True)
        return (shares[0] + 0.2 * sum(shares[1:]), classic["staple"]) if shares else (0, False)

    prices = prices or {}

    def typical(classic):
        return prices.get(_name(classic), {}).get("typical")

    open_ = [c for c in CLASSICS if (key(c["artist"]), key(c["title"])) not in skip]
    if cheap_only:  # unchecked ones stay, since nothing is known against them
        open_ = [c for c in open_ if typical(c) is None or typical(c) <= CHEAP]
    ranked = sorted(open_, key=fit, reverse=True)
    for_you = [c for c in ranked if fit(c)[0] > 0][:FOR_YOU]
    staples = [c for c in ranked if c["staple"] and c not in for_you][:STAPLES]

    def shelf(items):
        return [{k: c[k] for k in ("artist", "title", "year", "note", "families")}
                | {"cover": f"d{prices[_name(c)]['master_id']}"
                   if prices.get(_name(c), {}).get("image") else None}
                | {"typical": typical(c), "cheap": typical(c) is not None and typical(c) <= CHEAP}
                for c in sorted(items, key=lambda c: (key(c["artist"]), c["year"]))]

    return {"for_you": shelf(for_you), "staples": shelf(staples)}
