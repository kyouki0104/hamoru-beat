// 配信用オーバーレイ: サーバーの WebSocket から歌詞と再生位置を受け取って表示する
(function () {
  const preview = new URLSearchParams(location.search).has("preview");
  const stage = document.getElementById("stage");
  const linesEl = document.getElementById("lines");
  const songEl = document.getElementById("song");
  const esc = s => String(s || "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let settings = { style: "neon", orientation: "horizontal", font_size: 54, primary: "#e8f4ff", accent: "#7cc8ff", show_translation: true, show_title: true };
  let lyrics = null;
  let st = { t: 0, playing: false, offset: 0, at: performance.now() };
  let shown = -2;

  // プレビュー用のサンプル（再生中の曲がないときだけ）
  const DEMO = {
    title: "冬の星と、きみの声", artist: "Hamoru",
    lines: [
      { time: 0, text: "白い息が星に変わる夜", translation: "呼出的白气化作星辰的夜晚" },
      { time: 3.2, text: "Emm racks on racks", translation: "札束を積み上げて" },
      { time: 6.4, text: "もう一度だけ歌わせて", translation: "再让我唱一次就好" },
    ],
    offset: 0,
  };

  function applySettings() {
    const r = document.documentElement.style;
    r.setProperty("--fs", (settings.font_size || 54) * (preview ? 0.55 : 1) + "px");
    r.setProperty("--c1", settings.primary || "#e8f4ff");
    r.setProperty("--c2", settings.accent || "#7cc8ff");
    document.body.className = `s-${settings.style || "neon"} ${settings.orientation === "vertical" ? "vertical" : ""}`;
    shown = -2;
  }

  function now() {
    const base = st.t + (st.playing ? (performance.now() - st.at) / 1000 : 0);
    return base;
  }

  function source() {
    if (lyrics && lyrics.lines && lyrics.lines.length) return lyrics;
    return preview ? DEMO : null;
  }

  function indexAt(L, t) {
    let idx = -1;
    for (let i = 0; i < L.lines.length; i++) { if (L.lines[i].time <= t) idx = i; else break; }
    return idx;
  }

  function karaoke(text) {
    const s = esc(text) || "♪";
    return `<span class="k"><span class="base">${s}</span><span class="fill" aria-hidden="true">${s}</span></span>`;
  }

  function render(L, idx) {
    const cur = L.lines[idx];
    songEl.textContent = settings.show_title ? [L.title, L.artist].filter(Boolean).join(" ／ ") : "";
    if (!cur) { linesEl.innerHTML = ""; return; }
    const tr = settings.show_translation && cur.translation && cur.translation !== cur.text ? `<div class="tr enter">${esc(cur.translation)}</div>` : "";
    if (settings.style === "scroll3") {
      const prev = L.lines[idx - 1], next = L.lines[idx + 1];
      linesEl.innerHTML = `${prev ? `<div class="side">${esc(prev.text)}</div>` : ""}<div class="line enter">${karaoke(cur.text)}</div>${tr}${next ? `<div class="side">${esc(next.text)}</div>` : ""}`;
    } else {
      linesEl.innerHTML = `<div class="line enter">${karaoke(cur.text)}</div>${tr}`;
    }
  }

  function frame() {
    const L = source();
    if (L) {
      let t = now() + (L.offset || 0) + (st.offset || 0);
      if (L === DEMO) t = (performance.now() / 1000) % 9.6;
      const idx = indexAt(L, t);
      if (idx !== shown) { shown = idx; render(L, idx); }
      const cur = L.lines[idx];
      if (cur) {
        const next = L.lines[idx + 1];
        const end = next ? next.time : cur.time + 4;
        const p = Math.max(0, Math.min(1, (t - cur.time) / Math.max(0.3, (end - cur.time) * 0.85)));
        linesEl.style.setProperty("--p", p.toFixed(4));
      }
    } else if (shown !== -3) {
      shown = -3; linesEl.innerHTML = ""; songEl.textContent = "";
    }
    requestAnimationFrame(frame);
  }

  function connect() {
    const ws = new WebSocket(`ws://${location.host}/ws/live`);
    ws.onmessage = ev => {
      const m = JSON.parse(ev.data);
      if (m.type === "settings") { settings = { ...settings, ...m.live }; applySettings(); }
      else if (m.type === "lyrics") { lyrics = m; shown = -2; }
      else if (m.type === "state") { st = { t: m.t, playing: m.playing, offset: m.offset || 0, at: performance.now() }; }
    };
    ws.onclose = () => setTimeout(connect, 1500);
  }

  applySettings();
  connect();
  requestAnimationFrame(frame);
})();
