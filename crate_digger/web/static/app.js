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

async function loadBin() {
  const query = new URLSearchParams(new FormData(binForm));
  const picks = await api(`/api/recommendations?${query}`);
  document.getElementById("bin-list").replaceChildren(...picks.map(card));
  document.getElementById("bin-summary").textContent = picks.length
    ? `${picks.length} albums`
    : "The bin is empty. Raise the limit, or hunt for more bargains.";
}
binForm.oninput = loadBin;
binForm.onsubmit = event => event.preventDefault();

const storeForm = document.getElementById("store-form");

async function loadStore() {
  const list = await api(`/api/store-list?${new URLSearchParams(new FormData(storeForm))}`);
  const row = text => el("li", {}, el("label", { className: "tick" },
    el("input", { type: "checkbox" }), el("span", { textContent: text })));
  document.getElementById("store-albums").replaceChildren(...list.albums.map(a => {
    const prices = [a.fair && `fair ${Math.round(a.fair)}`,
      a.online !== null && `online from ${Math.round(a.online)}`,
      a.sample && "sample"].filter(Boolean).join(", ");
    return row(`${a.wished ? "★ " : ""}${a.new ? "+ " : ""}${a.artist}: ${a.title}` +
      `${a.year ? ` (${a.year})` : ""}${prices ? `  ·  ${prices}` : ""}`);
  }));
  if (!list.albums.length) {
    document.getElementById("store-albums").replaceChildren(
      el("li", { textContent: "No albums match. Choose a higher price or include more." }));
  }
  document.getElementById("store-artists").replaceChildren(...list.artists.map(row));

  const classics = document.getElementById("classics");
  classics.hidden = storeForm.elements.classics.value === "no";
  if (classics.hidden) return;
  const cheap = storeForm.elements.classics.value === "cheap" ? "1" : "";
  const found = await api(`/api/classics?cheap=${cheap}`);
  for (const [id, group] of [["classics-for-you", found.for_you], ["classics-staples", found.staples]]) {
    document.getElementById(id).replaceChildren(...group.map(c =>
      row(`${c.artist}: ${c.title} (${c.year})  ·  ${c.note}` +
        (c.typical === null ? "" : `  ·  online about ${c.typical.toFixed(c.typical < 10 ? 2 : 0)}`))));
  }
}
storeForm.oninput = loadStore;
storeForm.onsubmit = event => event.preventDefault();
document.getElementById("print").onclick = () => window.print();
document.querySelector("[data-view=store]").addEventListener("click", loadStore);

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

document.getElementById("budget-form").onsubmit = async event => {
  event.preventDefault();
  const summary = document.getElementById("budget-summary");
  try {
    const result = await api(`/api/budget?${new URLSearchParams(new FormData(event.target))}`);
    summary.textContent = result.albums.length
      ? `${result.albums.length} albums for ${money(result.total, result.albums[0].currency)}, ` +
        `${result.left.toFixed(2)} left over. Shipping not included.`
      : "Nothing priced fits that amount.";
    document.getElementById("budget-list").replaceChildren(...result.albums.map(card));
  } catch (error) {
    summary.textContent = error.message;
  }
};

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
  if (job.messages.length) { loadBin(); loadPicks(); loadWishlist(); loadReview(); }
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
  if (folder) startUpdate(["match", "enrich", "discover", "prices"], folder);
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
  };
});
filters.onsubmit = event => event.preventDefault();
filters.oninput = loadPicks;
loadOptions().then(loadPicks);
loadReview();
loadWishlist();
loadBin();
watchJob();
