"""The store list as one file to keep on a phone.

It has to work offline and in viewers that do not run scripts (such as the
iPhone Files preview), so covers are embedded and the filters and ticks are
plain HTML and CSS. Scripts only add search and remember ticks where allowed.
"""

from __future__ import annotations

import base64
import time
from html import escape

from . import classics, storelist
from .covers import CoverCache, image_type
from .normalize import key

_VIEWS = [("all", "Everything"), ("wishlist", "Wishlist"), ("picks", "My picks"),
          ("classics", "Classics"), ("artists", "Artists")]
_TOGGLES = [("new", "New to me"), ("cheap", "$5 and under"), ("hide", "Hide found")]

_CSS = """
:root { color-scheme: light dark; --bg: #fbfaf8; --surface: #f1efeb; --text: #171614;
  --muted: #76716a; --line: #e8e5df; --solid: #171614; --on: #fbfaf8; }
@media (prefers-color-scheme: dark) { :root { --bg: #111010; --surface: #1c1b19;
  --text: #f0ede8; --muted: #97918a; --line: #2b2925; --solid: #f0ede8; --on: #111010; } }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 900px; padding: 16px; background: var(--bg); color: var(--text);
  font: 14px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
h1 { font-size: 17px; margin: 0 0 12px; }
.meta { color: var(--muted); font-size: 12px; }
body > input { position: absolute; opacity: 0; pointer-events: none; }
.row { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 8px; scrollbar-width: none; }
.row label { flex: none; border: 1px solid var(--line); border-radius: 99px; padding: 6px 13px;
  color: var(--muted); cursor: pointer; }
#search { display: none; width: 100%; margin-bottom: 10px; padding: 10px 16px; border: 0;
  border-radius: 99px; background: var(--surface); color: var(--text); font-size: 16px; }
.js #search { display: block; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(145px, 1fr));
  gap: 22px 12px; margin-top: 8px; }
.tile { display: flex; flex-direction: column; cursor: pointer; }
.tile input { position: absolute; opacity: 0; pointer-events: none; }
.art { position: relative; aspect-ratio: 1; border-radius: 8px; overflow: hidden;
  background: var(--surface); display: flex; align-items: center; justify-content: center; }
.art span { padding: 10px; text-align: center; color: var(--muted); font-size: 12px; }
.art img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.tile strong { font-size: 13px; margin-top: 7px; }
.tile input:checked ~ * { opacity: .45; }
.tile input:checked ~ .art::after { content: "\\2713"; position: absolute; inset: 0; display: flex;
  align-items: center; justify-content: center; background: rgba(0,0,0,.6); color: #fff;
  font-size: 44px; }
.names { display: none; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
.names label { border: 1px solid var(--line); border-radius: 99px; padding: 8px 15px; }
.names input { position: absolute; opacity: 0; }
.names input:checked + span { text-decoration: line-through; color: var(--muted); }
#v-artists:checked ~ main .grid { display: none; }
#v-artists:checked ~ main .names { display: flex; }
#v-artists:checked ~ .albums-only { display: none; }
#v-wishlist:checked ~ main .tile:not([data-wish]) { display: none; }
#v-picks:checked ~ main .tile:not([data-src=picks]) { display: none; }
#v-classics:checked ~ main .tile[data-src=picks] { display: none; }
#t-new:checked ~ main .tile:not([data-new]) { display: none; }
#t-cheap:checked ~ main .tile:not([data-cheap]) { display: none; }
#t-hide:checked ~ main .tile:has(input:checked) { display: none; }
"""

_SCRIPT = """
document.documentElement.className = "js";
const found = new Set();
try { JSON.parse(localStorage.getItem("crate-found") || "[]").forEach(id => found.add(id)); } catch {}
document.querySelectorAll("main input[type=checkbox]").forEach(box => {
  box.checked = found.has(box.value);
  box.onchange = () => {
    box.checked ? found.add(box.value) : found.delete(box.value);
    try { localStorage.setItem("crate-found", JSON.stringify([...found])); } catch {}
  };
});
document.getElementById("search").oninput = event => {
  const words = event.target.value.trim().toLowerCase();
  document.querySelectorAll("[data-text]").forEach(item => {
    item.hidden = !item.dataset.text.includes(words);
    item.style.display = item.hidden ? "none" : "";
  });
};
"""


def _label(value: str) -> str:
    return {"hiphop": "hip hop"}.get(value, value)


def _price(album: dict) -> str:
    parts = []
    if album["online"] is not None:
        value = album["online"]
        parts.append(f"~${value:.2f}" if value < 10 else f"~${value:.0f}")
    if album["fair"]:
        parts.append(f"fair ${album['fair']:.0f}")
    if album["sample"]:
        parts.append("sample")
    return " · ".join(parts)


def _tile(album: dict, image: bytes | None) -> str:
    name = f"{album['artist']}|{album['title']}"
    flags = [f'data-src="{"picks" if album["source"] == "picks" else "classics"}"']
    if album["wished"]:
        flags.append("data-wish")
    if album["new"]:
        flags.append("data-new")
    if album["online"] is not None and album["online"] <= classics.CHEAP:
        flags.append("data-cheap")
    flags += [f"data-g-{genre}" for genre in album["genres"]]
    if album["year"]:
        flags.append(f'data-d="{album["year"] // 10 * 10}"')
    picture = ""
    if image:
        picture = (f'<img alt="" loading="lazy" src="data:{image_type(image)};base64,'
                   f'{base64.b64encode(image).decode()}">')
    details = " · ".join(filter(None, [str(album["year"] or ""), _price(album)]))
    star = "★ " if album["wished"] else ""
    return (f'<label class="tile" {" ".join(flags)} '
            f'data-text="{escape((album["artist"] + " " + album["title"]).lower())}">'
            f'<input type="checkbox" value="{escape(name)}">'
            f'<span class="art"><span>{escape(album["title"])}</span>{picture}</span>'
            f'<strong>{star}{escape(album["title"])}</strong>'
            f'<span>{escape(album["artist"])}</span>'
            f'<span class="meta">{escape(details)}</span></label>')


def _control(kind: str, group: str, identifier: str, checked: bool = False) -> str:
    return (f'<input type="{kind}" name="{group}" id="{identifier}"'
            f'{" checked" if checked else ""}>')


def build(conn, covers: CoverCache, prices: dict | None = None, today: str | None = None) -> str:
    """The whole page. Covers not yet on disk are downloaded first."""
    data = storelist.build(conn, prices)
    albums = sorted(data["albums"], key=lambda a: (key(a["artist"]), a["year"] or 0))
    covers.prefetch([a["cover"] for a in albums if a["cover"]])
    today = today or time.strftime("%d %b %Y")

    genres = sorted({g for a in albums for g in a["genres"]})
    decades = sorted({a["year"] // 10 * 10 for a in albums if a["year"]})
    inputs, rules, rows = [], [], []

    def row(prefix: str, group: str, options, kind="radio", only_albums=False):
        labels = []
        for index, (value, text) in enumerate(options):
            identifier = f"{prefix}-{value}"
            inputs.append(_control(kind, group or identifier, identifier,
                                   kind == "radio" and index == 0))
            rules.append(f'#{identifier}:checked ~ * label[for="{identifier}"] '
                         "{ background: var(--solid); border-color: var(--solid); "
                         "color: var(--on); }")
            labels.append(f'<label for="{identifier}">{escape(text)}</label>')
        extra = " albums-only" if only_albums else ""
        rows.append((extra, f'<div class="row">{"".join(labels)}</div>'))

    row("v", "view", _VIEWS)
    row("t", "", _TOGGLES, kind="checkbox", only_albums=True)
    row("g", "genre", [("any", "All genres")] + [(g, _label(g)) for g in genres],
        only_albums=True)
    row("d", "decade", [("any", "Any year")] + [(str(d), f"{str(d)[2:]}s") for d in decades],
        only_albums=True)
    rules += [f"#g-{g}:checked ~ main .tile:not([data-g-{g}]) {{ display: none; }}" for g in genres]
    rules += [f'#d-{d}:checked ~ main .tile:not([data-d="{d}"]) {{ display: none; }}'
              for d in decades]

    tiles = "".join(_tile(a, covers.get(a["cover"]) if a["cover"] else None) for a in albums)
    names = "".join(
        f'<label data-text="{escape(n.lower())}"><input type="checkbox" value="{escape(n)}|">'
        f"<span>{escape(n)}</span></label>" for n in data["artists"])
    # The filter rows sit beside the inputs so that CSS alone can react to them.
    bars = "".join(f'<div class="bar{extra}">{html}</div>' for extra, html in rows)
    return (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>crate-digger store list</title>"
        f"<style>{_CSS}{''.join(rules)}</style></head><body>"
        f"{''.join(inputs)}"
        f'<div class="bar"><h1>crate-digger <span class="meta">{escape(today)} · '
        f"{len(albums)} albums</span></h1>"
        '<input id="search" type="search" placeholder="Search artist or album"></div>'
        f"{bars}"
        f'<main><div class="grid">{tiles}</div><div class="names">{names}</div>'
        '<p class="meta">Tap a cover to tick it off. "~$" is what Discogs sellers ask, before '
        'shipping. "Fair" is the VG+ estimate. Shop prices vary.</p></main>'
        f"<script>{_SCRIPT}</script></body></html>\n"
    )
