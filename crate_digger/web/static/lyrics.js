"use strict";

// The browser records short clips, the server identifies them, and this page
// keeps its own clock between checks.
(() => {
  const CLIP_SECONDS = 10;
  const RECHECK_SECONDS = 25;
  const SILENCE_LEVEL = 0.008;
  const SILENCE_SECONDS = 1.5;
  const $ = id => document.getElementById(id);

  let audio = null;          // { context, stream, analyser, processor }
  let chunks = null;         // samples being recorded for identification
  let song = null;           // { title, artist, lines, startedAt, speed }
  let tracklist = [];
  let trackIndex = -1;
  // Seconds the lyrics run ahead of the music. A little lead feels in time, because
  // a line is timed to when it starts. Kept between songs and visits.
  const NUDGE_KEY = "crate-lyrics-lead";
  let nudge = Number(localStorage.getItem(NUDGE_KEY) ?? 0.3);
  const lyricsCache = new Map();   // artist|title -> lyrics, filled ahead of time
  let lineEls = [];
  let advanced = false;            // moved on to the next track by the clock or a gap
  let quietSince = null;
  let needsCheck = false;
  let lastCheck = 0;
  let busy = false;
  let currentLine = -1;
  let requestId = 0;

  const now = () => performance.now() / 1000;
  // Messages show briefly and then clear.
  let statusTimer;
  const status = (text, seconds = 3) => {
    $("status").textContent = text;
    clearTimeout(statusTimer);
    statusTimer = setTimeout(() => { $("status").textContent = ""; }, seconds * 1000);
  };
  const position = () => (now() - song.startedAt) * (1 + song.speed) + nudge;
  const loose = text => text.toLowerCase().replace(/\(.*?\)|\[.*?\]| - .*$/g, "").replace(/[^\p{L}\p{N}]/gu, "");

  function encodeWav(buffers, rate) {
    const length = buffers.reduce((sum, b) => sum + b.length, 0);
    const view = new DataView(new ArrayBuffer(44 + length * 2));
    const text = (at, value) => [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
    text(0, "RIFF"); view.setUint32(4, 36 + length * 2, true); text(8, "WAVEfmt ");
    view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
    view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true); view.setUint16(34, 16, true);
    text(36, "data"); view.setUint32(40, length * 2, true);
    let at = 44;
    for (const buffer of buffers) {
      for (const sample of buffer) {
        view.setInt16(at, Math.max(-1, Math.min(1, sample)) * 0x7fff, true);
        at += 2;
      }
    }
    return new Blob([view], { type: "audio/wav" });
  }

  const logged = new Set();

  async function loadSpins() {
    const spins = await api("/api/spins");
    $("history").hidden = !spins.length || $("lyrics").classList.contains("playing");
    $("spins").replaceChildren(...spins.map(s => el("li", { textContent:
      `${s.artist}: ${s.title} · ${s.plays} play${s.plays === 1 ? "" : "s"}, last ` +
      new Date(s.last_played * 1000).toLocaleDateString() })));
  }

  async function logSpin(albumId) {
    if (!albumId || logged.has(albumId)) return;
    logged.add(albumId);
    try {
      await api("/api/spin", { album_id: Number(albumId) });
      $("lines").prepend($("bars"));
  loadSpins();
    } catch (error) {
      logged.delete(albumId);
      status(error.message);
    }
  }

  // The selected record, or else a known album that the match names.
  function recordFor(artist, album) {
    if ($("record").value) return $("record").selectedOptions[0];
    return [...$("record").options].find(o => o.value && album &&
      loose(o.dataset.artist) === loose(artist) && loose(o.dataset.title) === loose(album));
  }

  function showArtById(coverId) {
    const source = `/api/cover/${encodeURIComponent(coverId)}`;
    $("art").hidden = false;
    $("art").src = source;
    $("backdrop").src = source;
    $("backdrop").classList.add("on");
  }

  function showArt(option) {
    const mbid = option?.dataset.mbid;
    const source = mbid ? `/api/cover/${encodeURIComponent(mbid)}` : "";
    $("art").hidden = !source;
    if (source) {
      $("art").src = source;
      $("backdrop").src = source;
    }
    $("backdrop").classList.toggle("on", Boolean(source));
  }

  function getLyrics(title, artist, album, duration) {
    const key = `${loose(artist)}|${loose(title)}`;
    if (!lyricsCache.has(key)) {
      const query = new URLSearchParams({ artist, title, album: album || "" });
      if (duration) query.set("duration", duration);
      const request = api(`/api/lyrics?${query}`);
      lyricsCache.set(key, request);
      request.catch(() => lyricsCache.delete(key));
    }
    return lyricsCache.get(key);
  }

  // Fetch the next track's lyrics while this one plays, so they are ready at the change.
  function prefetchNext() {
    const next = tracklist[trackIndex + 1];
    const record = $("record").selectedOptions[0];
    if (next && record && record.value) {
      getLyrics(next.title, record.dataset.artist, record.dataset.title, next.seconds).catch(() => {});
    }
  }

  async function show(title, artist, album, startedAt, speed, duration) {
    const id = ++requestId;
    const same = song && loose(song.title) === loose(title) && loose(song.artist) === loose(artist);
    if (same) {                       // only correct the drift
      advanced = false;
      song.startedAt = startedAt;
      song.speed = speed;
      return;
    }
    song = { title, artist, lines: [], startedAt, speed, duration };
    if (!audio) advanced = false;
    currentLine = -1;
    $("now").textContent = title;
    $("by").textContent = [artist, album].filter(Boolean).join(" · ");
    $("lyrics").classList.add("playing");
    $("history").hidden = true;
    lineEls = [];
    $("lines").replaceChildren($("bars"));
    kick();
    try {
      const lyrics = await getLyrics(title, artist, album, duration);
      if (id !== requestId) return;
      song.lines = lyrics.lines;
      const text = lyrics.lines.length ? lyrics.lines.map(l => l.text || "♪")
        : lyrics.instrumental ? ["Instrumental"]
        : lyrics.plain ? ["(no timing available)", ...lyrics.plain.split("\n")]
        : ["No lyrics found"];
      const notes = !lyrics.lines.length;
      lineEls = text.map(t => el("p", { textContent: t, className: notes ? "note current" : "" }));
      $("lines").replaceChildren($("bars"), ...lineEls);
      $("lines").scrollTop = 0;
      focusLines(-1);
      prefetchNext();
    } catch (error) {
      status(error.message);
    }
  }

  function selectTrack(index, startedAt) {
    if (index !== trackIndex + 1) advanced = false;
    trackIndex = index;
    const track = tracklist[index];
    const record = $("record").selectedOptions[0];
    [...$("tracks").children].forEach((li, i) => li.firstChild.classList.toggle("active", i === index));
    show(track.title, record.dataset.artist, record.dataset.title, startedAt, 0, track.seconds);
    logSpin(record.value);
  }

  async function identify() {
    if (busy || !audio) return;
    busy = true;
    needsCheck = false;
    const context = audio.context;
    const startedRecording = now();
    chunks = [];
    await new Promise(resolve => setTimeout(resolve, CLIP_SECONDS * 1000));
    const clip = chunks;
    chunks = null;
    try {
      if (!audio) return;
      const { match } = await api("/api/identify", encodeWav(clip, context.sampleRate), true);
      if (!audio) return;
      if (match) {
        const index = tracklist.findIndex(t => loose(t.title) === loose(match.title));
        if (index >= 0) {
          trackIndex = index;
          [...$("tracks").children].forEach((li, i) => li.firstChild.classList.toggle("active", i === index));
        }
        const record = recordFor(match.artist, match.album);
        // Only count the selected record if the music is actually on it.
        if (record && (index >= 0 || !$("record").value)) {
          showArt(record);
          logSpin(record.value);
          if (!record.dataset.mbid && match.cover) showArtById(match.cover);
        } else if (match.cover) {
          showArtById(match.cover);   // not a record we know, so use the art Shazam sent
        }
        advanced = false;
        show(match.title, match.artist, match.album, startedRecording - match.offset,
             match.speed, index >= 0 ? tracklist[index].seconds : null);
      } else {
        status("No match");
      }
    } catch (error) {
      status(error.message);
      if (error.status === 501) stopChecking();   // identification not installed
    } finally {
      busy = false;
      lastCheck = now();
    }
  }

  let checking = true;
  const stopChecking = () => { checking = false; };

  // A gap followed by sound means the next track has started.
  function watchSilence(level) {
    if (level < SILENCE_LEVEL) {
      quietSince ??= now();
      return;
    }
    if (quietSince !== null && now() - quietSince >= SILENCE_SECONDS) {
      if (advanced && song) {
        song.startedAt = now();          // already showing the next track, so start it now
      } else if (trackIndex >= 0 && trackIndex + 1 < tracklist.length && song) {
        selectTrack(trackIndex + 1, now());
      }
      advanced = false;
      needsCheck = true;
    }
    quietSince = null;
  }

  // Apple Music style: the sung line is bright and centered, the rest fade and blur.
  function focusLines(index) {
    const lines = $("lines");
    lineEls.forEach((line, i) => {
      if (line.classList.contains("note")) return;
      const distance = Math.abs(i - index);
      line.classList.toggle("current", i === index);
      line.style.filter = index < 0 || distance === 0 ? "none" : `blur(${Math.min(3, distance * 0.7)}px)`;
    });
    // The visualizer sits right under the line being sung.
    const line = lineEls[index];
    if (line) line.after($("bars")); else lines.prepend($("bars"));
    const target = line || $("bars");
    lines.scrollTo({ top: target.offsetTop - lines.clientHeight * 0.3, behavior: "smooth" });
  }

  function highlight() {
    if (!song || !song.lines.length) return;
    const at = position();
    let index = -1;
    while (index + 1 < song.lines.length && song.lines[index + 1].time <= at) index++;
    if (index === currentLine) return;
    currentLine = index;
    focusLines(index);
  }

  const BARS = 44;
  const levels = new Float32Array(BARS);
  let pulse = 0;

  function paintBars(data) {
    const canvas = $("bars");
    const ratio = window.devicePixelRatio || 1;
    if (canvas.clientWidth && canvas.width !== Math.round(canvas.clientWidth * ratio)) {
      canvas.width = Math.round(canvas.clientWidth * ratio);
      canvas.height = Math.round(canvas.clientHeight * ratio);
    }
    const paint = canvas.getContext("2d");
    paint.clearRect(0, 0, canvas.width, canvas.height);
    const gap = canvas.width / BARS;
    const width = Math.max(2, gap * 0.55);
    paint.fillStyle = "rgba(255,255,255,0.85)";
    for (let i = 0; i < BARS; i++) {
      // Low and mid frequencies carry the music, so only those are shown.
      const from = Math.floor(i * 0.9);
      let sum = 0;
      for (let k = from; k < from + 2; k++) sum += data ? data[k] : 0;
      const target = sum / 2 / 255;
      levels[i] += (target - levels[i]) * (target > levels[i] ? 0.5 : 0.12);
      const height = Math.max(width, levels[i] ** 1.3 * canvas.height);
      paint.beginPath();
      paint.roundRect(i * gap + (gap - width) / 2, (canvas.height - height) / 2, width, height, width / 2);
      paint.fill();
    }
  }

  let drawing = false;
  const kick = () => { if (!drawing) { drawing = true; requestAnimationFrame(draw); } };

  function draw() {
    highlight();
    if (!audio) {
      // Nothing to hear, so a quiet motion stands in while a song is shown.
      const t = performance.now() / 1000;
      paintBars(song ? Uint8Array.from({ length: 64 }, (_, i) =>
        40 + 28 * Math.sin(t * 1.6 + i * 0.5) * Math.sin(t * 0.7 + i * 0.13)) : null);
      $("art").parentElement.style.transform = "";
      if (song) requestAnimationFrame(draw); else drawing = false;
      return;
    }
    const data = new Uint8Array(audio.analyser.frequencyBinCount);
    audio.analyser.getByteFrequencyData(data);
    paintBars(data);
    const bass = (data[1] + data[2] + data[3] + data[4]) / 4 / 255;
    pulse += (bass - pulse) * 0.25;
    $("art").parentElement.style.transform = `scale(${1 + pulse * 0.035})`;
    requestAnimationFrame(draw);
  }

  async function start() {
    const deviceId = $("input").value;
    // Voice call processing would distort music, so switch it all off.
    const stream = await navigator.mediaDevices.getUserMedia({ audio: {
      deviceId: deviceId ? { exact: deviceId } : undefined,
      echoCancellation: false, noiseSuppression: false, autoGainControl: false,
    } });
    const context = new AudioContext();
    const source = context.createMediaStreamSource(stream);
    const analyser = context.createAnalyser();
    analyser.fftSize = 256;
    const processor = context.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = event => {
      const samples = event.inputBuffer.getChannelData(0);
      if (chunks) chunks.push(new Float32Array(samples));
      watchSilence(Math.sqrt(samples.reduce((s, v) => s + v * v, 0) / samples.length));
    };
    source.connect(analyser);
    source.connect(processor);
    processor.connect(context.destination);   // outputs silence
    audio = { context, stream, analyser, processor };
    checking = true;
    needsCheck = true;    // identify right away
    $("listen").textContent = "Stop";
    $("lyrics").classList.add("listening");
    listInputs();
    kick();
  }

  function stop() {
    audio.stream.getTracks().forEach(t => t.stop());
    audio.context.close();
    audio = null;
    $("listen").textContent = "Listen";
    $("lyrics").classList.remove("listening");
    kick();
  }

  async function listInputs() {
    const devices = await navigator.mediaDevices.enumerateDevices();
    const selected = $("input").value;
    const inputs = devices.filter(d => d.kind === "audioinput" && d.label);
    if (!inputs.length) return;
    $("input").replaceChildren(el("option", { value: "", textContent: "Default microphone" }),
      ...inputs.map(d => el("option", { value: d.deviceId, textContent: d.label })));
    $("input").value = selected;
  }

  // When a track is due to end, show the next one's lyrics, so they are there at the change.
  function followClock() {
    if (!song || !song.duration || advanced || trackIndex < 0 || trackIndex + 1 >= tracklist.length) return;
    if (position() - nudge < song.duration - 0.5) return;
    advanced = true;
    needsCheck = true;        // confirm it once the new track has started
    selectTrack(trackIndex + 1, now() + 1);   // a gap of a second or two usually comes first
  }

  setInterval(() => {
    followClock();
    if (audio && checking && (needsCheck || now() - lastCheck > RECHECK_SECONDS)) identify();
    if (!audio) highlight();
  }, 500);

  $("listen").onclick = () => audio ? stop() : start().catch(e => status(`Cannot use the input: ${e.message}`));
  $("input").onchange = () => { if (audio) { stop(); start(); } };
  const retime = change => {
    nudge = Math.round((nudge + change) * 100) / 100;
    localStorage.setItem(NUDGE_KEY, nudge);
    status(`${nudge >= 0 ? "+" : ""}${nudge.toFixed(2)}s`);
  };
  $("earlier").onclick = () => retime(-0.25);
  $("later").onclick = () => retime(0.25);

  // Clicking a track starts its lyrics by hand, with or without listening.
  $("record").onchange = async () => {
    trackIndex = -1;
    tracklist = [];
    $("tracks").replaceChildren();
    const id = $("record").value;
    showArt(id ? $("record").selectedOptions[0] : null);
    if (!id) return;
    try {
      const found = await api(`/api/tracklist?album_id=${encodeURIComponent(id)}`);
      tracklist = found.tracks;
      if (found.mbid && !$("record").selectedOptions[0].dataset.mbid) {
        $("record").selectedOptions[0].dataset.mbid = found.mbid;
        showArt($("record").selectedOptions[0]);
      }
    } catch (error) {
      return status(error.message);
    }
    $("tracks").replaceChildren(...tracklist.map((track, i) => el("li", {},
      el("button", { textContent: `${i + 1}. ${track.title}`, onclick: () => selectTrack(i, now()) }))));
  };

  // In full screen the controls fade out after a few seconds without movement.
  let calmTimer;
  const wake = () => {
    $("lyrics").classList.remove("calm");
    clearTimeout(calmTimer);
    if (document.fullscreenElement) calmTimer = setTimeout(() => $("lyrics").classList.add("calm"), 3000);
  };
  ["mousemove", "touchstart", "keydown", "click"].forEach(name => $("lyrics").addEventListener(name, wake));
  document.addEventListener("fullscreenchange", wake);
  $("fullscreen").onclick = () => document.fullscreenElement
    ? document.exitFullscreen() : $("lyrics").requestFullscreen();
  loadSpins();

  api("/api/records").then(records => $("record").append(...records.map(r => {
    const option = el("option", { value: r.album_id,
      textContent: `${r.owned ? "★ " : ""}${r.artist}: ${r.title}` });
    Object.assign(option.dataset, { artist: r.artist, title: r.title, mbid: r.mbid || "" });
    return option;
  })));
})();
