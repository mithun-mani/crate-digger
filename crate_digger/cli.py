"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import budget, classics, db, demo, export, library, matching, pipeline, ranking, synth
from .config import load_config
from .covers import CoverCache, cover_folder
from .sources.http import SourceError

DEMO_DB = "data/demo/crate.db"


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="crate", description="Vinyl picks from your listening.")
    parser.add_argument("--db", help="database file (default data/crate.db)")
    parser.add_argument("--demo", action="store_true", help="use the sample library")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text):
        return sub.add_parser(name, help=help_text)

    add("demo", "build a sample library to try the app")
    cmd = add("synth", "write a synthetic Spotify export")
    cmd.add_argument("folder", nargs="?", default="data/synthetic")
    cmd.add_argument("--plays", type=int, default=6000)
    cmd = add("import", "load a Spotify Extended Streaming History folder")
    cmd.add_argument("folder", nargs="+", help="the folder; spaces in the name are fine")
    for name, help_text, default in (
        ("match", "match releases to albums with MusicBrainz", 300),
        ("discover", "find related albums (artists to look around)", 20),
        ("enrich", "fetch year, genres, rating and tracklists", 150),
        ("prices", "fetch Discogs vinyl prices", 75),
    ):
        add(name, help_text).add_argument("--limit", type=int, default=default)
    cmd = add("update", "import, then match, discover, enrich and price")
    cmd.add_argument("folder", nargs="*", help="a history folder to import first")
    cmd = add("collection", "mark your Discogs records as owned (from Discogs, or a CSV)")
    cmd.add_argument("csv", nargs="?", help="a collection export; without it, Discogs is read directly")
    add("review", "list releases that need a manual fix")
    cmd = add("recommend", "show ranked picks")
    cmd.add_argument("--sort", choices=ranking.SORTS, default="best")
    cmd.add_argument("--max-price", type=float)
    cmd.add_argument("--genre")
    cmd.add_argument("--decade", type=int)
    cmd.add_argument("--pressing", choices=["original", "reissue", "colored", "180g"])
    cmd.add_argument("--kind", choices=ranking.KINDS)
    cmd.add_argument("--owned", choices=["no", "only", "all"], default="no")
    cmd.add_argument("--limit", type=int, default=20)
    cmd.add_argument("--basis", choices=ranking.BASES, default="lowest",
                     help="compare by lowest listing or VG+ estimate")
    cmd.add_argument("--why", action="store_true", help="include the explanation")
    add("classics", "check what the dollar bin classics go for on Discogs")
    cmd = add("export", "save the store list as one file for your phone")
    cmd.add_argument("path", nargs="?", default="data/crate-list.html")
    cmd = add("budget", "best set of albums for an amount of money")
    cmd.add_argument("amount", type=float)
    cmd.add_argument("--basis", choices=ranking.BASES, default="lowest")
    cmd = add("serve", "open the web app")
    cmd.add_argument("--port", type=int, default=8765)
    cmd.add_argument("--demo", action="store_true", default=argparse.SUPPRESS,
                     help="use the sample library")
    cmd.add_argument("--no-browser", action="store_true")
    return parser


def _update_steps(command: str, limit: int | None, conn, config) -> None:
    if not config.contact:
        _say("Tip: set `contact` in config.toml. MusicBrainz asks every client to identify itself.")
    if command == "update":
        pipeline.run(conn, config, pipeline.STEPS, _say)
    else:
        steps = ["match", "enrich"] if command == "match" else [command]
        pipeline.run(conn, config, steps, _say, limit)


def _print_picks(picks: list[dict], why: bool) -> None:
    if not picks:
        print("Nothing matches. Import a history first, or relax the filters.")
    for number, pick in enumerate(picks, 1):
        price = "-" if pick["price"] is None else f"{pick['price']:.2f} {pick['currency']}"
        if pick["sample_price"]:
            price += " (sample)"
        if pick["basis"] == "lowest" and pick["suggested"].get("vg_plus"):
            price += f"  (VG+ about {pick['suggested']['vg_plus']:.2f})"
        year = f" ({pick['year']})" if pick["year"] else ""
        new = " [new to you]" if pick["kind"] == "discovery" else ""
        print(f"{number:3}. {pick['artist']}: {pick['title']}{year}{new}  "
              f"taste {pick['taste']:.0f}  from {price}")
        if why:
            print(f"     {pick['explanation']}")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    config = load_config()
    use_demo = args.command == "demo" or args.demo
    db_path = args.db or (DEMO_DB if use_demo else config.db_path)
    conn = None
    try:
        if args.command == "synth":
            for path in synth.write_history(args.folder, args.plays):
                print(path)
            return 0
        if args.command == "demo" and not args.db:
            Path(db_path).unlink(missing_ok=True)  # always a fresh sample
        conn = db.connect(db_path)
        if args.command == "demo":
            count = demo.build(conn, Path(db_path).parent / "history")
            print(f"Sample library ready with {count} picks. Run: python3 -m crate_digger serve --demo")
        elif args.command == "import" or (args.command == "update" and args.folder):
            print(pipeline.import_history(conn, " ".join(args.folder)))
        if args.command in ("match", "discover", "enrich", "prices", "update", "classics"):
            _update_steps(args.command, getattr(args, "limit", None), conn, config)
        if args.command == "collection":
            if args.csv:
                print(f"Marked {library.import_discogs_csv(conn, args.csv)} records as owned")
            else:
                pipeline.run(conn, config, ["collection"], _say)
        if args.command == "review":
            for item in matching.review_list(conn):
                print(f"{item['plays']:4} plays  {item['artist']}: {item['album']}")
        if args.command == "recommend":
            _print_picks(ranking.recommendations(
                conn, sort=args.sort, max_price=args.max_price, genre=args.genre,
                decade=args.decade, pressing=args.pressing, owned=args.owned, kind=args.kind, limit=args.limit, basis=args.basis,
            ), args.why)
        if args.command == "export":
            covers = CoverCache(
                cover_folder(db_path), config.user_agent,
                lookup=lambda cover_id: classics.cover_url(classics.price_file(db_path), cover_id))
            page = export.build(conn, covers,
                                classics.load_prices(classics.price_file(db_path)))
            Path(args.path).write_text(page, encoding="utf-8")
            print(f"Saved {args.path} ({len(page) / 1e6:.1f} MB). Send it to your phone.")
        if args.command == "budget":
            result = budget.best_set(conn, args.amount, args.basis)
            _print_picks(result["albums"], why=False)
            print(f"Total {result['total']:.2f}, {result['left']:.2f} left. Shipping not included.")
        if args.command == "serve":
            conn.close()
            from .web.server import serve
            serve(db_path, config, args.port, open_browser=not args.no_browser, demo=use_demo)
    except (SourceError, OSError, ValueError) as error:
        _say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        _say("Stopped. Progress so far is saved.")
        return 130
    finally:
        if conn:
            conn.close()
    return 0
