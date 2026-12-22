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
    src: `/api/cover/${encodeURIComponent(pick.mbid)}` });
  img.onerror = () => img.replaceWith(el("div", { className: "cover" }));
  return img;
}

function markButton(pick, mark, label, on) {
  const button = el("button", { type: "button", textContent: label });
  button.onclick = async () => {
    await api("/api/mark", { album_id: pick.album_id, mark, on });
    loadPicks();
    loadBin();
  };
  return button;
}

function wishButton(pick) {
  const button = el("button", { type: "button",
    textContent: pick.wished ? "★ Wishlisted" : "☆ Wishlist" });
  button.onclick = async () => {
    await api("/api/wishlist", { album_id: pick.album_id, remove: pick.wished });
    pick.wished = !pick.wished;
    button.textContent = pick.wished ? "★ Wishlisted" : "☆ Wishlist";
    loadWishlist();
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
    : `${pick.basis === "vg_plus" ? "VG+ estimate" : "lowest listing"}, ` +
      (age < 1 ? "just checked" : `checked ${age}h ago`);

  const { near_mint: mint, vg_plus: good } = pick.suggested;
  const estimates = [mint && `Near Mint ${mint.toFixed(2)}`, good && `VG+ ${good.toFixed(2)}`]
    .filter(Boolean).join(", ");
  const worn = pick.basis === "lowest" && good && pick.price !== null && pick.price < 0.75 * good;

  const why = el("p", { className: "why", textContent: pick.explanation, title: "Show all" });
  why.onclick = () => why.classList.toggle("open");

  return el("li", {},
    cover(pick),
    el("div", { className: "body" },
      el("h3", { textContent: pick.title },
        pick.kind === "discovery" && el("span", { className: "badge", textContent: "new to you" }),
        pick.barely && el("span", { className: "badge", textContent: "barely played" }),
        pick.owned && el("span", { className: "badge", textContent: "owned" })),
      el("div", { className: "artist", textContent: pick.artist }),
      el("div", { className: "meta", textContent: meta }),
      why,
      el("div", { className: "actions" },
        markButton(pick, "owned", pick.owned ? "I don't own this" : "I own this", !pick.owned),
        wishButton(pick),
        markButton(pick, "hidden", "Not interested", true))),
    el("div", { className: "side" },
      pick.price !== null && el("div", { className: "price", textContent: pick.price.toFixed(2) },
        el("small", { textContent: pick.currency })),
      el("div", { className: "meta", textContent: note }),
      estimates && el("div", { className: "meta", textContent: `est. ${estimates}` }),
      worn && el("div", { className: "warn", textContent: "cheap: check its condition" }),
      tags && el("div", { className: "meta", textContent: tags }),
      el("a", { href: link, target: "_blank", rel: "noreferrer", textContent: "Discogs ↗" })));
}

async function loadPicks() {
  const query = new URLSearchParams(new FormData(filters));
  const picks = await api(`/api/recommendations?${query}`);
  if (query.toString() !== new URLSearchParams(new FormData(filters)).toString()) return;
  document.getElementById("list").replaceChildren(...picks.map(card));
  document.getElementById("summary").textContent =
    picks.length ? `${picks.length} albums` : "Nothing matches. Relax a filter or import a history.";
}

const binForm = document.getElementById("bin-form");

let binRequest = 0;
async function loadBin() {
  const id = ++binRequest;
  const query = new URLSearchParams(new FormData(binForm));
  const budget = query.get("budget");
  const summary = document.getElementById("bin-summary");
  try {
    const result = await api(`/api/${budget ? "budget" : "recommendations"}?${query}`);
    if (id !== binRequest) return;
    const picks = budget ? result.albums : result;
    document.getElementById("bin-list").replaceChildren(...picks.map(card));
    summary.textContent = !picks.length ? "Nothing fits. Raise a limit, or hunt for more."
      : budget ? `${picks.length} albums for ${money(result.total, picks[0].currency)}, ` +
        `${result.left.toFixed(2)} left over. Shipping not included.`
      : `${picks.length} albums`;
  } catch (error) {
    summary.textContent = error.message;
  }
}
binForm.oninput = loadBin;
binForm.onsubmit = event => event.preventDefault();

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

const money = (value, currency) => `${value.toFixed(2)} ${currency || ""}`.trim();

function sparkline(history) {
  const values = history.map(h => h.lowest).filter(v => v !== null);
  if (values.length < 2) return null;
  const low = Math.min(...values), span = Math.max(...values) - low || 1;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "spark");
  svg.setAttribute("width", "160");
  svg.setAttribute("height", "32");
  const line = document.createElementNS(svg.namespaceURI, "polyline");
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "2");
  line.setAttribute("points", values.map((v, i) =>
    `${2 + i * 156 / (values.length - 1)},${29 - (v - low) / span * 26}`).join(" "));
  svg.append(line);
  return svg;
}

function wishCard(item) {
  const target = el("input", { type: "number", min: "1", step: "1", placeholder: "target",
    value: item.target ?? "" });
  target.onchange = async () => {
    await api("/api/wishlist", { album_id: item.album_id, target: target.value });
    loadWishlist();
  };
  const facts = [
    item.lowest === null ? "no price yet" : `lowest ${money(item.lowest, item.currency)}`,
    item.vg_plus && `VG+ about ${money(item.vg_plus, item.currency)}`,
    item.change !== null && `${item.change <= 0 ? "down" : "up"} ${Math.abs(item.change).toFixed(2)} since first check`,
    `${item.history.length} price check${item.history.length === 1 ? "" : "s"}`,
    item.is_sample === 1 && "sample price, not real",
  ].filter(Boolean).join(" · ");
  const remove = el("button", { textContent: "Remove", onclick: async () => {
    await api("/api/wishlist", { album_id: item.album_id, remove: true });
    loadWishlist();
    loadPicks();
  } });
  return el("li", { className: item.reached ? "reached" : "" },
    cover(item),
    el("div", { className: "body" },
      el("h3", { textContent: item.title },
        item.reached && el("span", { className: "badge", textContent: "at your price" })),
      el("div", { className: "artist", textContent: item.artist }),
      el("div", { className: "meta", textContent: facts }),
      sparkline(item.history),
      el("div", { className: "actions" }, el("label", {}, "Target price", target), remove,
        item.release_id && el("a", { href: `https://www.discogs.com/sell/release/${item.release_id}`,
          target: "_blank", rel: "noreferrer", textContent: "Discogs" }))));
}

async function loadWishlist() {
  const items = await api("/api/wishlist");
  const reached = items.filter(i => i.reached).length;
  document.getElementById("wish-count").textContent =
    items.length ? `(${reached ? `${reached} at price` : items.length})` : "";
  document.getElementById("wish-list").replaceChildren(...items.map(wishCard));
}

// Profile: the owned collection and the listening history.
let profileTab = "collection";

function when(seconds) {
  return seconds ? new Date(seconds * 1000).toLocaleDateString(undefined,
    { year: "numeric", month: "short" }) : "";
}

function stat(value, label) {
  return el("div", { className: "stat" },
    el("div", { className: "value", textContent: String(value) }),
    el("div", { className: "label", textContent: label }));
}

function topList(title, rows) {
  const most = Math.max(1, ...rows.map(r => r.minutes));
  return el("section", {}, el("h3", { textContent: title }),
    ...rows.map(r => el("div", { className: "bar" },
      el("span", { className: "name", textContent: r.name }),
      el("span", { className: "track" }, el("span", { className: "fill",
        style: `width:${Math.max(4, 100 * r.minutes / most)}%` })),
      el("span", { className: "num", textContent: `${Math.round(r.minutes / 60)}h` }))));
}

function profileTile(item) {
  const time = item.minutes >= 120 ? `${Math.round(item.minutes / 60)} h` : item.minutes ? `${item.minutes} min` : "";
  const facts = [item.year, item.plays ? `${item.plays} plays` : "not played", time,
    item.last_played ? `last ${when(item.last_played)}` : ""].filter(Boolean).join(" · ");
  const more = el("div", { className: "pt-tracks", hidden: true });
  const tile = el("div", { className: "pt", tabIndex: 0 },
    el("div", { className: "pt-art" }, cover(item),
      item.owned && el("span", { className: "badge", textContent: "owned" })),
    el("div", { className: "pt-title", textContent: item.title }),
    el("div", { className: "pt-sub", textContent: item.artist }),
    el("div", { className: "pt-sub", textContent: facts }), more);
  const toggle = async () => {
    if (!more.hidden) { more.hidden = true; return; }
    if (!more.childElementCount) {
      const tracks = await api(`/api/played-tracks?album_id=${item.album_id}`);
      more.append(...(tracks.length ? tracks.map(t => el("div", {},
        el("span", { textContent: t.title }), el("span", { textContent: `${t.plays}x` })))
        : [el("div", { textContent: "No plays in your history." })]));
    }
    more.hidden = false;
  };
  tile.onclick = toggle;
  tile.onkeydown = event => { if (event.key === "Enter") toggle(); };
  return tile;
}

async function loadProfile() {
  const query = encodeURIComponent(document.getElementById("profile-search").value.trim());
  const empty = document.getElementById("profile-empty");
  const listening = profileTab === "listening";
  document.getElementById("listen-sort-label").hidden = !listening;
  document.getElementById("listen-owned-label").hidden = !listening;
  const data = await api(`/api/profile?q=${listening ? "" : query}`);
  const info = data.summary;
  document.getElementById("stats").replaceChildren(
    stat(info.owned, "records owned"),
    ...(info.has_history ? [stat(info.albums_heard, "albums listened to"),
      stat(info.hours.toLocaleString(), "hours played"),
      stat(info.plays.toLocaleString(), "plays"),
      stat(when(info.first_played), "history starts")] : []));
  document.getElementById("tops").replaceChildren(...(info.has_history
    ? [topList("Top artists", info.top_artists), topList("Top genres", info.top_genres)] : []));
  let items = data.collection;
  if (listening) {
    const sort = document.getElementById("listen-sort").value;
    const owned = document.getElementById("listen-owned").value;
    items = await api(`/api/listening?sort=${sort}&owned=${owned}&q=${query}`);
  }
  empty.hidden = items.length > 0;
  empty.textContent = query ? "Nothing matches."
    : listening ? "No Spotify history yet. Import it on the Update tab and it will appear here."
    : "No records yet. Use Sync my Discogs collection on the Update tab.";
  document.getElementById("profile-grid").replaceChildren(...items.map(profileTile));
}

document.querySelectorAll("#profile-tabs button").forEach(button => {
  button.onclick = () => {
    profileTab = button.dataset.tab;
    document.querySelectorAll("#profile-tabs button")
      .forEach(b => b.setAttribute("aria-pressed", b === button));
    loadProfile();
  };
});
document.getElementById("profile-search").oninput = loadProfile;
document.getElementById("listen-sort").onchange = loadProfile;
document.getElementById("listen-owned").onchange = loadProfile;

let polling = false;
async function watchJob() {
  if (polling) return;
  polling = true;
  const state = document.getElementById("job-state");
  let job;
  do {
    job = await api("/api/job");
    state.textContent = job.demo ? "Updates are off in the sample library."
      : job.running ? "Working..." : job.error ? `Stopped: ${job.error}` : "";
    document.getElementById("job-log").textContent = job.messages.join("\n");
    document.querySelectorAll("#update button, #check-wishlist, #hunt")
      .forEach(b => { b.disabled = job.running || job.demo; });
    if (job.running) await new Promise(resolve => setTimeout(resolve, 2000));
  } while (job.running);
  polling = false;
  if (job.messages.length) { loadBin(); loadPicks(); loadWishlist(); loadReview(); loadProfile(); }
}

async function startUpdate(steps, folder) {
  try {
    await api("/api/update", { steps, folder });
    watchJob();
  } catch (error) {
    document.getElementById("job-state").textContent = error.message;
  }
}

document.querySelectorAll("[data-steps]").forEach(button => {
  button.onclick = () => startUpdate(button.dataset.steps.split(" "));
});
document.getElementById("import-form").onsubmit = event => {
  event.preventDefault();
  const folder = event.target.elements.folder.value.trim();
  if (folder) startUpdate(["collection", "match", "enrich", "discover", "prices"], folder);
};
document.getElementById("check-wishlist").onclick = () => {
  document.querySelector("[data-view=update]").click();
  startUpdate(["wishlist"]);
};

document.getElementById("hunt").onclick = () => {
  document.querySelector("[data-view=update]").click();
  startUpdate(["discover", "hunt"]);
};

document.querySelectorAll("nav button").forEach(button => {
  button.onclick = () => {
    document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b === button));
    document.querySelectorAll("main").forEach(m => { m.hidden = m.id !== button.dataset.view; });
    button.scrollIntoView({ block: "nearest", inline: "center" });
  };
});
// A link like /#profile opens that view.
const start = document.querySelector(`nav [data-view="${location.hash.slice(1)}"]`);
if (start) start.click();
filters.onsubmit = event => event.preventDefault();
filters.oninput = loadPicks;
loadOptions().then(loadPicks);
loadReview();
loadWishlist();
loadBin();
loadProfile();
watchJob();
