"use strict";

// The browser records short clips, the server identifies them, and this page
// keeps its own clock between checks.
(() => {
  // A short clip is tried first; longer ones only if it finds nothing.
  const CLIP_STEPS = [4, 7, 10];
  const SEND_RATE = 16000;
  // Pause after a track starts before checking it, so the needle noise is skipped.
  const SETTLE_SECONDS = 2;
  // A gap this close to the end of a track means the next track is starting.
  const NEAR_END_SECONDS = 12;
  const LEAD_KEY = "crate-lyrics-lead";
  const SILENCE_LEVEL = 0.008;
  const SILENCE_SECONDS = 1.5;
  const $ = id => document.getElementById(id);

  let audio = null;          // { context, stream, analyser, processor }
  let chunks = null;         // samples being recorded for identification
  let song = null;           // { title, artist, lines, startedAt, speed }
  let tracklist = [];
  let trackIndex = -1;
  // Seconds the lyrics run ahead of the music. Lines are timed to when they start, and
  // eyes need a moment, so a little lead feels in time. Kept between visits.
  let lead = Number(localStorage.getItem(LEAD_KEY) ?? 0.25);
  let clipStart = null;      // when the first recorded sample was played
  let recorded = 0;          // samples recorded for the clip so far
  let quietSince = null;
  let checkAt = null;        // when to identify next, or null to stay quiet
  let predicted = false;     // the current track was assumed, not heard yet
  let busy = false;
  let currentLine = -1;
  let requestId = 0;

  const now = () => performance.now() / 1000;
  // Messages show briefly and then clear, so they never sit over the lyrics.
  let statusTimer;
  const status = (text, seconds = 3) => {
    $("status").textContent = text;
    clearTimeout(statusTimer);
    statusTimer = setTimeout(() => { $("status").textContent = ""; }, seconds * 1000);
  };
  const position = () => (now() - song.startedAt) * (1 + song.speed) + lead;
  const loose = text => text.toLowerCase().replace(/\(.*?\)|\[.*?\]| - .*$/g, "").replace(/[^\p{L}\p{N}]/gu, "");

  // Phone-quality audio is plenty for matching and uploads a third of the data.
  function downsample(buffers, fromRate) {
    const all = new Float32Array(buffers.reduce((n, b) => n + b.length, 0));
    let at = 0;
    for (const buffer of buffers) { all.set(buffer, at); at += buffer.length; }
    const ratio = fromRate / SEND_RATE;
    const out = new Float32Array(Math.floor(all.length / ratio));
    for (let i = 0; i < out.length; i++) {
      const from = Math.floor(i * ratio), to = Math.max(from + 1, Math.floor((i + 1) * ratio));
      let sum = 0;
      for (let k = from; k < to; k++) sum += all[k];
      out[i] = sum / (to - from);
    }
    return out;
  }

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

  async function show(title, artist, album, startedAt, speed, duration) {
    const id = ++requestId;
    const same = song && loose(song.title) === loose(title) && loose(song.artist) === loose(artist);
    if (same) {
      // Each check is a little noisy, so move partway toward it instead of jumping.
      const shift = startedAt - song.startedAt;
      song.startedAt += Math.abs(shift) > 2 ? shift : shift / 2;
      song.speed = speed;
      return;
    }
    song = { title, artist, lines: [], startedAt, speed, duration };
    currentLine = -1;
    $("now").textContent = title;
    $("by").textContent = [artist, album].filter(Boolean).join(" · ");
    $("lyrics").classList.add("playing");
    $("history").hidden = true;
    $("lines").replaceChildren();
    const query = new URLSearchParams({ artist, title, album: album || "" });
    if (duration) query.set("duration", duration);
    try {
      const lyrics = await api(`/api/lyrics?${query}`);
      if (id !== requestId) return;
      song.lines = lyrics.lines;
      const text = lyrics.lines.length ? lyrics.lines.map(l => l.text || "♪")
        : lyrics.instrumental ? ["Instrumental"]
        : lyrics.plain ? ["(no timing available)", ...lyrics.plain.split("\n")]
        : ["No lyrics found"];
      const notes = !lyrics.lines.length;
      $("lines").replaceChildren(...text.map(t => el("p", { textContent: t,
        className: notes ? "note current" : "" })));
      $("lines").scrollTop = 0;
      focusLines(-1);
    } catch (error) {
      status(error.message);
    }
  }

  function selectTrack(index, startedAt) {
    trackIndex = index;
    const track = tracklist[index];
    const record = $("record").selectedOptions[0];
    [...$("tracks").children].forEach((li, i) => li.firstChild.classList.toggle("active", i === index));
    show(track.title, record.dataset.artist, record.dataset.title, startedAt, 0, track.seconds);
    logSpin(record.value);
  }

  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

  async function identify() {
    if (busy || !audio) return;
    busy = true;
    checkAt = null;
    $("listen").textContent = "Listening";
    const { context } = audio;
    chunks = [];
    clipStart = null;
    recorded = 0;
    try {
      for (const seconds of CLIP_STEPS) {
        while (audio && recorded < seconds * context.sampleRate) await wait(100);
        if (!audio) return;
        const clip = encodeWav([downsample(chunks, context.sampleRate)], SEND_RATE);
        const { match, slow } = await api("/api/identify", clip, true);
        if (!audio) return;
        if (match) return matched(match);
        if (slow) status("Shazam is slow");
      }
      status("No match");
    } catch (error) {
      status(error.message);
    } finally {
      chunks = null;         // stop recording once there is an answer
      busy = false;
      $("listen").textContent = "Listen";
    }
  }

  async function matched(match) {
    const known = recordFor(match.artist, match.album);
    // A record we know gives the track list, so the next tracks can follow on their own.
    if (known && $("record").value !== known.value) {
      $("record").value = known.value;
      await loadRecord();
    }
    const index = tracklist.findIndex(t => loose(t.title) === loose(match.title));
    if (index >= 0) markTrack(index);
    const record = recordFor(match.artist, match.album);
    // Only count the selected record if the music is actually on it.
    if (record && (index >= 0 || !$("record").value)) {
      if (!predicted || trackIndex !== index) logSpin(record.value);
      if (record.dataset.mbid) showArt(record);
      else if (match.cover) showArtById(match.cover);
    } else if (match.cover) {
      showArtById(match.cover);   // not a record we know, so use the art Shazam sent
    }
    predicted = false;
    show(match.title, match.artist, match.album, clipStart - match.offset,
         match.speed, index >= 0 ? tracklist[index].seconds : null);
  }

  function markTrack(index) {
    trackIndex = index;
    [...$("tracks").children].forEach((li, i) => li.firstChild.classList.toggle("active", i === index));
  }

  // An LP is played through, so the next track follows the current one. It is checked
  // once afterwards in case the needle was moved instead.
  function advance(startedAt) {
    if (trackIndex < 0 || trackIndex + 1 >= tracklist.length) return false;
    predicted = true;
    selectTrack(trackIndex + 1, startedAt);
    checkAt = now() + SETTLE_SECONDS + 3;
    return true;
  }

  // The music is heard again after a gap: a new track, a skip, or a new side.
  function soundResumed() {
    const left = song && song.duration ? song.duration - (position() - lead) : null;
    if (left !== null && left < NEAR_END_SECONDS && advance(now())) return;
    checkAt = now() + SETTLE_SECONDS;
  }

  // Tracks that run on without a gap are followed by the clock.
  function followClock() {
    if (!song || !song.duration || busy) return;
    const over = position() - lead - song.duration;
    if (over > 1) advance(song.startedAt + song.duration / (1 + song.speed));
  }

  // A gap followed by sound means the next track has started.
  function watchSilence(level) {
    if (level < SILENCE_LEVEL) {
      quietSince ??= now();
      return;
    }
    if (quietSince !== null && now() - quietSince >= SILENCE_SECONDS) soundResumed();
    quietSince = null;
  }

  // Apple Music style: the sung line is bright and centered, the rest fade and blur.
  function focusLines(index) {
    const lines = $("lines");
    [...lines.children].forEach((line, i) => {
      if (line.classList.contains("note")) return;
      const distance = Math.abs(i - index);
      line.classList.toggle("current", i === index);
      line.style.filter = index < 0 || distance === 0 ? "none" : `blur(${Math.min(3, distance * 0.7)}px)`;
    });
    const line = lines.children[index];
    if (line) lines.scrollTo({ top: line.offsetTop - lines.clientHeight * 0.3, behavior: "smooth" });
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

  function draw() {
    highlight();
    if (!audio) {
      paintBars(null);
      $("art").parentElement.style.transform = "";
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
      if (chunks) {
        // This buffer ended just now, so its first sample played one buffer ago.
        clipStart ??= now() - samples.length / event.inputBuffer.sampleRate;
        chunks.push(new Float32Array(samples));
        recorded += samples.length;
      }
      watchSilence(Math.sqrt(samples.reduce((s, v) => s + v * v, 0) / samples.length));
    };
    source.connect(analyser);
    source.connect(processor);
    processor.connect(context.destination);   // outputs silence
    audio = { context, stream, analyser, processor };
    checkAt = now();       // identify right away
    $("stop").hidden = false;
    $("lyrics").classList.add("listening");
    listInputs();
    draw();
  }

  function stop() {
    audio.stream.getTracks().forEach(t => t.stop());
    audio.context.close();
    audio = null;
    chunks = null;
    checkAt = null;
    $("stop").hidden = true;
    $("listen").textContent = "Listen";
    $("lyrics").classList.remove("listening");
    requestAnimationFrame(draw);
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

  setInterval(() => {
    followClock();
    if (audio && checkAt !== null && now() >= checkAt) identify();
    if (!audio) highlight();
  }, 250);

  // Listen asks again: right away if the mic is already open.
  $("listen").onclick = () => {
    if (!audio) return start().catch(e => status(`Cannot use the input: ${e.message}`));
    if (busy) return;
    predicted = false;
    checkAt = now();
  };
  $("stop").onclick = () => audio && stop();
  $("input").onchange = () => { if (audio) { stop(); start(); } };
  const retime = change => {
    lead = Math.round((lead + change) * 100) / 100;
    localStorage.setItem(LEAD_KEY, lead);
    status(`Lyrics run ${Math.abs(lead).toFixed(2)}s ${lead >= 0 ? "ahead of" : "behind"} the music.`);
  };
  $("earlier").onclick = () => retime(-0.25);
  $("later").onclick = () => retime(0.25);

  // Clicking a track starts its lyrics by hand, with or without listening.
  async function loadRecord() {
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
  }
  $("record").onchange = loadRecord;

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
