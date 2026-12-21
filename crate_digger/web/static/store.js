"use strict";

// The shop list: a grid of covers, filtered in the page. Ticks are remembered
// in this browser.
(() => {
  const $ = id => document.getElementById(id);
  const FOUND_KEY = "crate-found";
  const found = new Set(JSON.parse(localStorage.getItem(FOUND_KEY) || "[]"));
  const state = { view: "all", genre: "", decade: "", sort: "best", search: "",
                  fresh: false, cheap: false, hide: false };
  let data = { albums: [], artists: [] };

  const idOf = (artist, title = "") => `${artist}|${title}`;
  const shelf = name => name.replace(/^the /i, "").toLowerCase();

  function toggle(id) {
    found.has(id) ? found.delete(id) : found.add(id);
    localStorage.setItem(FOUND_KEY, JSON.stringify([...found]));
    render();
  }

  function chip(label, pressed, onclick) {
    const button = el("button", { type: "button", className: "chip", textContent: label, onclick });
    button.setAttribute("aria-pressed", pressed);
    return button;
  }

  function choices(node, name, options) {
    node.replaceChildren(...options.map(([value, label]) =>
      chip(label, state[name] === value, () => { state[name] = value; render(); })));
  }

  function tile(album) {
    const id = idOf(album.artist, album.title);
    const art = el("div", { className: "art" }, el("span", { textContent: album.title }));
    if (album.cover) {
      const img = el("img", { alt: "", loading: "lazy", src: `/api/cover/${encodeURIComponent(album.cover)}` });
      img.onerror = () => img.remove();
      art.append(img);
    }
    const prices = [
      album.online !== null && `~$${album.online < 10 ? album.online.toFixed(2) : Math.round(album.online)}`,
      album.fair && `fair $${Math.round(album.fair)}`,
      album.sample && "sample",
    ].filter(Boolean).join(" · ");
    const button = el("button", { type: "button", className: "tile", title: album.note || "Mark as found",
      onclick: () => toggle(id) },
      art,
      el("strong", { textContent: `${album.wished ? "★ " : ""}${album.title}` }),
      el("span", { textContent: album.artist }),
      el("span", { className: "meta", textContent: [album.year, prices].filter(Boolean).join(" · ") }));
    button.setAttribute("aria-pressed", found.has(id));
    return button;
  }

  function matches(album) {
    const text = `${album.artist} ${album.title}`.toLowerCase();
    return (state.view === "all"
        || (state.view === "wishlist" && album.wished)
        || (state.view === "picks" && album.source === "picks")
        || (state.view === "classics" && album.source !== "picks"))
      && (!state.genre || album.genres.includes(state.genre))
      && (!state.decade || (album.year && `${Math.floor(album.year / 10) * 10}` === state.decade))
      && (!state.fresh || album.new)
      && (!state.cheap || (album.online !== null && album.online <= 5))
      && (!state.hide || !found.has(idOf(album.artist, album.title)))
      && text.includes(state.search);
  }

  const order = {
    best: () => 0,
    az: (a, b) => shelf(a.artist).localeCompare(shelf(b.artist)) || (a.year || 0) - (b.year || 0),
    price: (a, b) => (a.online ?? 1e9) - (b.online ?? 1e9),
  };

  function render() {
    const artists = state.view === "artists";
    choices($("store-view"), "view", [["all", "Everything"], ["wishlist", "Wishlist"],
      ["picks", "My picks"], ["classics", "Dollar bin classics"], ["artists", "Artists"]]);
    $("store-refine").hidden = artists;

    const genres = [...new Set(data.albums.flatMap(a => a.genres))].sort();
    const decades = [...new Set(data.albums.filter(a => a.year).map(a => `${Math.floor(a.year / 10) * 10}`))].sort();
    choices($("store-genre"), "genre", [["", "All genres"],
      ...genres.map(g => [g, g === "hiphop" ? "hip hop" : g])]);
    choices($("store-decade"), "decade", [["", "Any year"], ...decades.map(d => [d, `${d.slice(2)}s`])]);
    $("store-toggles").replaceChildren(...[["fresh", "New to me"], ["cheap", "$5 and under"],
      ["hide", "Hide found"]].map(([name, label]) =>
      chip(label, state[name], () => { state[name] = !state[name]; render(); })));

    const shown = data.albums.filter(matches).sort(order[state.sort]);
    const names = data.artists.filter(name => name.toLowerCase().includes(state.search));
    $("store-grid").hidden = artists;
    $("store-names").hidden = !artists;
    $("store-grid").replaceChildren(...shown.map(tile));
    $("store-names").replaceChildren(...names.map(name =>
      chip(name, found.has(idOf(name)), () => toggle(idOf(name)))));
    const count = artists ? names.length : shown.length;
    $("store-count").textContent = count
      ? `${count} ${artists ? "artists" : "albums"} · tap one to tick it off`
      : "Nothing matches those filters.";
    $("store-clear").hidden = !found.size;
  }

  $("store-search").oninput = event => { state.search = event.target.value.trim().toLowerCase(); render(); };
  $("store-sort").onchange = event => { state.sort = event.target.value; render(); };
  $("store-clear").onclick = () => { found.clear(); localStorage.removeItem(FOUND_KEY); render(); };

  async function load() {
    data = await api("/api/store-list");
    render();
  }
  document.querySelector("[data-view=store]").addEventListener("click", load);
  load();
})();
