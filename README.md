# crate-digger

Vinyl recommendations from your Spotify listening history, plus live synced
lyrics while a record plays. Runs entirely on your computer.

## Try it with sample data

Needs Python 3.11 or newer. No installs, accounts or keys.

```sh
python3 -m crate_digger demo
python3 -m crate_digger serve --demo
```

The sample library is synthetic. Its prices are invented and labeled as such.

## Use your own history

1. Request your **Extended Streaming History** from Spotify (Account, Privacy
   settings). Unzip it into `data/`. Any folder layout works, including nested
   folders and names with spaces, because every `Streaming_History_Audio*.json`
   file underneath is found. Podcast, audiobook and video files are ignored.
2. Copy `config.example.toml` to `config.toml` and fill in what you have.
3. Run everything, then open the app:

```sh
python3 -m crate_digger update data/Spotify\ Extended\ Streaming\ History
python3 -m crate_digger serve
```

Quote the folder or escape its spaces, or leave them bare: the command joins what
you type. You can also paste the folder on the Update tab. The username, IP
address and device details in the export are never copied into the database.

MusicBrainz allows about one request per second, so the first run takes a
while. It is safe to stop and run again: answers are cached and progress is
kept. Run `update` (no folder) again to work further down your history.

| Key in `config.toml` | Where to get it (free) | Without it |
| --- | --- | --- |
| `contact` | Your email or a URL | MusicBrainz may throttle you |
| `discogs_token` | https://www.discogs.com/settings/developers | No prices or pressings |

Similar artists come from ListenBrainz, which needs no account.

## Commands

Run as `python3 -m crate_digger <command>`. Add `--help` for options.

| Command | What it does |
| --- | --- |
| `update [folder]` | Import, match, discover, fetch details and prices |
| `collection` | Sync your vinyl from Discogs (needs `discogs_token`) |
| `import`, `match`, `discover`, `enrich`, `prices` | The same steps one at a time |
| `recommend` | Ranked picks in the terminal, with filters and `--why` |
| `review` | Releases that could not be matched (fix them in the web app) |
| `collection file.csv` | Mark a Discogs collection export as owned, without the token |
| `classics` | Check what the dollar bin classics go for on Discogs |
| `budget 100` | The best set of albums for that amount |
| `serve` | The web app |

## In the web app

- **Compare prices by** lowest listing or VG+ estimate (needs Discogs seller
  settings for real estimates).
- **Bargains:** albums under a price each, and an optional total to spend. "Hunt
  for more" finds and prices albums you have not played much.
- **Barely played:** a filter for albums with fewer than 10 plays or 3 tracks
  heard. "New to you" covers albums you have not played.
- **Store list:** a grid of covers to hunt for, with your wishlist, picks and
  widely pressed **dollar bin classics**, plus artists to flip through. Filter by
  genre, decade or price, and tap an album to tick it off.
- **Export to phone:** saves that list, covers included, as one HTML file that
  works offline. AirDrop it or save it to iCloud Drive, then open it on the
  phone. Also: `python3 -m crate_digger export`.
- **Profile:** your collection as a cover grid, plus your Spotify history: totals, top
  artists and genres, and every album you have listened to (search, sort by time,
  plays or recency, filter owned). Click an album to see which tracks you played.
- **Wishlist:** set a target price. Each price check is kept, so you can see the
  trend. Prices are only checked when you ask.
- **Update:** import a history folder and refresh data without the terminal.
- **Turntable:** full screen lyrics, and a log of records played. A logged record
  gives its artist a small boost in your picks. It is not marked as owned: keep
  your collection in Discogs. `collection` (or Update) reads your vinyl
  records straight from Discogs; it can also load a CSV export.

## Live lyrics

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[lyrics]'
.venv/bin/crate serve
```

Open the Lyrics tab, pick the input (microphone, or line-in from your preamp)
and press Listen. Choosing the record on the turntable lets the app move to the
next track after a gap, and lets you click any track to follow it by hand. When
a track is due to end, the next one's lyrics are shown ahead of the change.

Identification uses `shazamio`, an **unofficial**, reverse engineered Shazam
client. It is free, but it is not endorsed by Shazam and could stop working.
The rest of the app does not depend on it. Expect timing within about half a
second; the -0.25s and +0.25s buttons correct the rest and the setting is remembered.

## How picks are scored

- **Taste** (0 to 100): amount of recent listening (40%), share of plays
  finished (20%), how much of the album you have heard (20%), and front to back
  listens (20%). Listening loses half its weight after a year.
- **Best overall**: 65% taste, 15% community rating, 10% vinyl availability and
  recent pressings, 10% price.
- **Value**: taste discounted by price.

Prices are the **lowest current Discogs listing** among a few representative
pressings, in any condition and before shipping. Discogs does not publish median
prices. If you fill in your Discogs seller settings (nothing needs to be listed
for sale), picks also show its estimated Near Mint and VG+ prices.

## Privacy

- Username, IP address and user agent are never read into the database.
- `data/`, databases, exports and `config.toml` are git-ignored.
- What leaves your computer: artist, album and track names go to MusicBrainz,
  Discogs, ListenBrainz and LRCLIB; covers are downloaded once from the Cover Art
  Archive and kept in `data/`; while listening, short audio clips are fingerprinted and sent to
  Shazam.
- The web app only accepts connections from this computer.

## Disk use

Cover art is one small file (about 30 to 70 KB) per album in `data/covers/`, shared
with the sample library and capped at 100 MB. The covers shown longest ago are
dropped first. Saved API answers live in the database and expire after 30 days.
It is always safe to delete `data/covers/`.

## Development

```sh
python3 -m unittest
```
