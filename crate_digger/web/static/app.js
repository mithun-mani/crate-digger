"use strict";

// Build elements with textContent only, since names come from outside sources.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

async function api(path, body, raw) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "X-Crate": "1", "Content-Type": raw ? "audio/wav" : "application/json" },
    body: raw ? body : JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error), { status: response.status });
  return data;
}

const filters = document.getElementById("filters");

function cover(pick) {
  if (!pick.mbid) return el("div", { className: "cover" });
  const img = el("img", { className: "cover", alt: "", loading: "lazy",
    src: `https://coverartarchive.org/release-group/${encodeURIComponent(pick.mbid)}/front-250` });
  img.onerror = () => img.replaceWith(el("div", { className: "cover" }));
  return img;
}

function markButton(pick, mark, label, on) {
  const button = el("button", { type: "button", textContent: label });
  button.onclick = async () => {
    await api("/api/mark", { album_id: pick.album_id, mark, on });
    loadPicks();
  };
  return button;
}

function card(pick) {
  const meta = [pick.year, pick.genres.slice(0, 2).join(", "), `taste ${Math.round(pick.taste)}`]
    .filter(Boolean).join(" · ");
  const link = pick.release_id
    ? `https://www.discogs.com/sell/release/${pick.release_id}`
    : `https://www.discogs.com/search/?type=all&q=${encodeURIComponent(pick.artist + " " + pick.title)}`;
  const tags = [...new Set(pick.pressings.flatMap(p => p.tags))].join(", ");
  const age = pick.priced_at ? Math.round((Date.now() / 1000 - pick.priced_at) / 3600) : 0;
  const note = pick.price === null ? "no price yet"
    : pick.sample_price ? "sample price, not real"
    : `lowest listing, ${age < 1 ? "just checked" : `checked ${age}h ago`}`;

  const { near_mint: mint, vg_plus: good } = pick.suggested;
  const estimates = [mint && `Near Mint ${mint.toFixed(2)}`, good && `VG+ ${good.toFixed(2)}`]
    .filter(Boolean).join(", ");
  const worn = good && pick.price !== null && pick.price < 0.75 * good;

  return el("li", {},
    cover(pick),
    el("div", { className: "body" },
      el("h3", { textContent: `${pick.artist}: ${pick.title}` },
        pick.kind === "discovery" && el("span", { className: "badge", textContent: "new to you" }),
        pick.owned && el("span", { className: "badge", textContent: "owned" })),
      el("div", { className: "meta", textContent: meta }),
      el("p", { textContent: pick.explanation }),
      el("div", { className: "actions" },
        markButton(pick, "owned", pick.owned ? "I don't own this" : "I own this", !pick.owned),
        markButton(pick, "hidden", "Not interested", true))),
    el("div", { className: "side" },
      el("div", { className: "price",
        textContent: pick.price === null ? "" : `${pick.price.toFixed(2)} ${pick.currency}` }),
      el("div", { className: "meta", textContent: note }),
      estimates && el("div", { className: "meta", textContent: `estimated: ${estimates}` }),
      worn && el("div", { className: "meta warn", textContent: "cheap: check its condition" }),
      tags && el("div", { className: "meta", textContent: tags }),
      el("a", { href: link, target: "_blank", rel: "noreferrer", textContent: "Discogs" })));
}

async function loadPicks() {
  const query = new URLSearchParams(new FormData(filters));
  const picks = await api(`/api/recommendations?${query}`);
  document.getElementById("list").replaceChildren(...picks.map(card));
  document.getElementById("summary").textContent =
    picks.length ? `${picks.length} albums` : "Nothing matches. Relax a filter or import a history.";
}

async function loadOptions() {
  const options = await api("/api/options");
  const fill = (name, values, label = v => v) => filters.elements[name].append(
    ...values.map(v => el("option", { value: v, textContent: label(v) })));
  fill("genre", options.genres);
  fill("decade", options.decades, v => `${v}s`);
  fill("pressing", options.pressings);
}

async function loadReview() {
  const items = await api("/api/review");
  document.getElementById("review-count").textContent = items.length ? `(${items.length})` : "";
  document.getElementById("review-list").replaceChildren(...items.map(item => {
    const input = el("input", { placeholder: "Album title", value: item.album });
    const send = async album => {
      await api("/api/resolve", { artist_key: item.artist_key, album_key: item.album_key, album });
      loadReview();
      loadPicks();
    };
    return el("li", {},
      el("div", { className: "body" },
        el("h3", { textContent: `${item.artist}: ${item.album}` }),
        el("div", { className: "meta",
          textContent: `${item.plays} plays, for example "${item.sample_track}"` })),
      input,
      el("button", { textContent: "Use this album", onclick: () => input.value.trim() && send(input.value) }),
      el("button", { textContent: "Ignore", onclick: () => send(null) }));
  }));
}

document.querySelectorAll("nav button").forEach(button => {
  button.onclick = () => {
    document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b === button));
    document.querySelectorAll("main").forEach(m => { m.hidden = m.id !== button.dataset.view; });
  };
});
filters.onsubmit = event => event.preventDefault();
filters.oninput = loadPicks;
loadOptions().then(loadPicks);
loadReview();
