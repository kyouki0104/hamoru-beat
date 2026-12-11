// Hamoru Beat フロントエンド（ビルド不要の素の ES Modules）— by 遊星
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s = "") => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmss = s => { s = Math.max(0, s || 0); return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`; };
const icon = id => `<svg><use href="#i-${id}"/></svg>`;

const STEMS = {
  lead: { name: "メイン", sub: "主旋律の声", short: "CH-1" },
  backing: { name: "ハモリ", sub: "コーラス", short: "CH-2" },
  inst: { name: "伴奏", sub: "楽器", short: "CH-3" },
};
const MODE_LABEL = { harmony: "ハモリ残し", inst: "完全インスト", three: "3トラック分離" };
const LIVE_STYLES = [
  { group: "配信向け", items: [
    { id: "neon", name: "ネオン・カラオケ", desc: "光がにじみ、歌った所から色が付く" },
    { id: "glass", name: "すりガラス", desc: "半透明の帯で、どんな背景でも読める" },
    { id: "outline", name: "くっきり縁取り", desc: "太い縁取りで ゲーム実況にも" },
  ]},
  { group: "動きのある字幕", items: [
    { id: "flow", name: "流れる光", desc: "グラデーションが流れ続ける" },
    { id: "scroll3", name: "3行スクロール", desc: "前の行と次の行も表示" },
    { id: "type", name: "タイプライター", desc: "1文字ずつ現れる" },
  ]},
];

// ---------- API ----------
async function api(path, opts = {}) {
  const init = { ...opts };
  if (opts.json !== undefined) {
    init.method = init.method || "POST";
    init.headers = { "content-type": "application/json" };
    init.body = JSON.stringify(opts.json);
  }
  const r = await fetch(path, init);
  if (!r.ok) {
    let msg = `エラーが発生しました（${r.status}）`;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}
function toast(msg, isErr = false) {
  const t = $("#toast");
  t.textContent = msg; t.classList.toggle("err", isErr); t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 3200);
}
// 曲名から決まるカバー色（アートワークがなくても見分けられる）
// ジャケット（v1.2）：埋め込み画像があればそれ。なければ、曲名から作った「波形」の絵（作者が選んだ案 3）
function coverHash(s = "") { let h = 2166136261; for (const c of s) { h ^= c.codePointAt(0); h = Math.imul(h, 16777619) >>> 0; } return h; }
function coverStyle(title = "") {
  const a = coverHash(title) % 360;
  return `background: linear-gradient(180deg, hsl(${a},28%,15%), #0d0d12);`;
}
function coverWave(title = "") {
  const h = coverHash(title), a = h % 360, b = (a + 40 + (h >> 9) % 80) % 360;
  let r = h, bars = "";
  for (let i = 0; i < 28; i++) {
    r = Math.imul(r ^ (r >>> 13), 1103515245) >>> 0;
    const v = (0.25 + ((r % 1000) / 1000) * 0.75) * Math.sin(Math.PI * (i + 1) / 29), H = v * 100;
    bars += `<rect x="${(i * 7.1 + 2).toFixed(1)}" y="${(50 - H / 2).toFixed(1)}" width="4.2" height="${H.toFixed(1)}" rx="2.1"/>`;
  }
  return `<svg class="cv-wave" viewBox="0 0 200 100" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="cw${h}" x1="0" x2="1"><stop offset="0" stop-color="hsl(${a},80%,68%)"/><stop offset="1" stop-color="hsl(${b},80%,62%)"/></linearGradient></defs><g fill="url(#cw${h})">${bars}</g></svg>`;
}
// text: true のときは曲名も入れる（大きいジャケット用）
function coverArt(t, text = false) {
  if (t?.has_cover) return `<img class="cover-img" src="/api/tracks/${t.id}/cover" alt="" loading="lazy">`;
  return coverWave(t?.title) + (text ? `<span class="cv-t">${esc(t?.title || "")}</span><span class="cv-m">HAMORU BEAT</span>` : "");
}
const initial = t => esc([...(t || "♪")][0]);

// ---------- テーマ（v1.2・DEVLOG #18 #23） ----------
const ACCENTS = [
  ["sakura", "さくら", "#ff9ec4"], ["ice", "アイスブルー", "#8fd3ff"], ["honey", "はちみつ", "#f2c66d"],
  ["mint", "ミント", "#7fe0b8"], ["coral", "コーラル", "#ff9a85"], ["lavender", "ラベンダー", "#b9a4ff"],
];
function applyTheme(theme = {}) {
  const mode = theme.mode === "light" ? "light" : "dark";
  const accent = ACCENTS.some(a => a[0] === theme.accent) ? theme.accent : "sakura";
  document.documentElement.dataset.theme = mode;
  document.documentElement.dataset.accent = accent;
  try { localStorage.setItem("hamoru.theme", JSON.stringify({ mode, accent })); } catch {}
}
// ---------- アプリ画面のタイトルバー（v1.2・DEVLOG #21） ----------
// pywebview の中で開いたときだけ、最小化・最大化・閉じる と、上部バーでの移動・端でのサイズ変更を使う。ブラウザ版では何もしない。
function setupAppWindow() {
  const api = window.pywebview?.api;
  if (!api || document.documentElement.classList.contains("in-app")) return;
  const root = document.documentElement;
  root.classList.add("in-app");
  const setMax = m => { root.classList.toggle("maximized", !!m); $("#winMax")?.setAttribute("aria-label", m ? "元のサイズに戻す" : "最大化"); };
  const toggleMax = async () => setMax(await api.toggle_maximize());
  $("#winMin").onclick = () => api.minimize();
  $("#winMax").onclick = toggleMax;
  $("#winClose").onclick = () => api.close();
  // 上部バーの何もないところをダブルクリックで最大化／元に戻す
  $(".top").addEventListener("dblclick", e => { if (e.target === e.currentTarget) toggleMax(); });
  api.is_maximized().then(setMax);
  // 枠がないので、右端・下端・右下の角をドラッグしてサイズを変える
  $$(".rz").forEach(h => h.addEventListener("pointerdown", async e => {
    e.preventDefault();
    const dir = h.dataset.rz, x0 = e.screenX, y0 = e.screenY;
    const [w0, h0] = await api.get_size();
    let next = null, busy = false;
    const flush = async () => { if (!next || busy) return; busy = true; const [w, hh] = next; next = null; await api.resize(w, hh); busy = false; flush(); };
    const move = ev => {
      const w = dir.includes("e") ? Math.max(1100, w0 + ev.screenX - x0) : w0;
      const hh = dir.includes("s") ? Math.max(700, h0 + ev.screenY - y0) : h0;
      next = [Math.round(w), Math.round(hh)]; flush();
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }));
}
window.addEventListener("pywebviewready", setupAppWindow);

// スライダーの「進んだ分」を色で見せる（v1.2）
function syncRange(el) { if (!el) return; const min = Number(el.min) || 0, max = Number(el.max) || 100; el.style.setProperty("--fill", `${((el.value - min) / (max - min)) * 100}%`); }
document.addEventListener("input", e => { if (e.target.matches?.('input[type="range"]')) syncRange(e.target); });
new MutationObserver(() => $$('input[type="range"]').forEach(syncRange)).observe(document.body || document.documentElement, { childList: true, subtree: true });

const cssVar = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// ---------- 状態 ----------
const state = { settings: null, system: null, tracks: [], track: null, lyrics: null, sepView: "simple", query: "", liveClients: 0 };

// ---------- 配信オーバーレイとの同期 ----------
const live = {
  ws: null,
  connect() {
    const ws = new WebSocket(`ws://${location.host}/ws/live`);
    ws.onclose = () => setTimeout(() => live.connect(), 1500);
    this.ws = ws;
  },
  send(msg) { if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(msg)); },
};

// ---------- オーディオエンジン（Web Audio で各トラックを同時再生） ----------
class Engine {
  constructor() {
    this.ctx = null; this.buffers = {}; this.nodes = {}; this.gains = {}; this.analysers = {};
    this.playing = false; this.startAt = 0; this.offset = 0; this.duration = 0;
    this.levels = { lead: 1, backing: 1, inst: 0.85 }; this.muted = {}; this.master = null;
  }
  ensureCtx() {
    if (!this.ctx) { this.ctx = new AudioContext(); this.master = this.ctx.createGain(); this.master.connect(this.ctx.destination); }
    return this.ctx;
  }
  async load(track) {
    this.stop(true);
    const ctx = this.ensureCtx();
    this.buffers = {}; this.muted = {};
    await Promise.all(track.stems.map(async s => {
      const ab = await (await fetch(`/api/tracks/${track.id}/stems/${s}`)).arrayBuffer();
      this.buffers[s] = await ctx.decodeAudioData(ab);
    }));
    this.duration = Math.max(...Object.values(this.buffers).map(b => b.duration));
    for (const s of Object.keys(this.buffers)) {
      if (!this.gains[s]) {
        this.gains[s] = ctx.createGain(); this.analysers[s] = ctx.createAnalyser(); this.analysers[s].fftSize = 512;
        this.gains[s].connect(this.analysers[s]).connect(this.master);
      }
      this.applyGain(s);
    }
    this.offset = 0;
  }
  get time() { return this.playing ? Math.min(this.duration, this.ctx.currentTime - this.startAt) : this.offset; }
  play() {
    if (!Object.keys(this.buffers).length) return;
    const ctx = this.ensureCtx(); ctx.resume();
    if (this.offset >= this.duration - 0.05) this.offset = 0;
    const when = ctx.currentTime + 0.05;
    this.nodes = {};
    for (const [s, buf] of Object.entries(this.buffers)) {
      const n = ctx.createBufferSource(); n.buffer = buf; n.connect(this.gains[s]); n.start(when, this.offset); this.nodes[s] = n;
    }
    this.nodes[Object.keys(this.nodes)[0]].onended = () => { if (this.playing && this.time >= this.duration - 0.2) { this.stop(); this.offset = 0; onEngineChange(); } };
    this.startAt = when - this.offset; this.playing = true;
  }
  stop(reset = false) {
    if (this.playing) this.offset = this.time;
    for (const n of Object.values(this.nodes)) { try { n.onended = null; n.stop(); } catch {} }
    this.nodes = {}; this.playing = false;
    if (reset) this.offset = 0;
  }
  toggle() { this.playing ? this.stop() : this.play(); }
  seek(t) { const was = this.playing; this.stop(); this.offset = Math.max(0, Math.min(t, this.duration)); if (was) this.play(); }
  applyGain(s) { if (this.gains[s]) this.gains[s].gain.setTargetAtTime(this.muted[s] ? 0 : this.levels[s], this.ctx.currentTime, 0.015); }
  setLevel(s, v) { this.levels[s] = v; this.applyGain(s); }
  setMuted(s, m) { this.muted[s] = m; this.applyGain(s); }
  setMaster(v) { this.ensureCtx(); this.master.gain.value = v; }
  level(s) {
    const a = this.analysers[s]; if (!a || !this.playing) return 0;
    const d = new Float32Array(a.fftSize); a.getFloatTimeDomainData(d);
    let p = 0; for (const x of d) p = Math.max(p, Math.abs(x));
    return Math.min(1, p * 1.15);
  }
}
const engine = new Engine();

// ---------- 下部プレーヤー ----------
function onEngineChange() {
  $("#btnPlay").innerHTML = icon(engine.playing ? "pause" : "play");
  $("#btnPlay").setAttribute("aria-label", engine.playing ? "一時停止" : "再生");
  $("#btnPlay").classList.toggle("is-playing", engine.playing);
}
function updateNowPlaying() {
  const t = state.track;
  $("#npTitle").textContent = t ? t.title : "曲が選ばれていません";
  $("#npSub").textContent = t ? [t.artist, t.key ? `KEY ${t.key.label}` : "", t.key?.bpm ? `BPM ${Math.round(t.key.bpm)}` : ""].filter(Boolean).join(" ・ ") : "ライブラリから曲を選んでください";
  $("#npCover").style.cssText = t ? coverStyle(t.title) : "";
  $("#npCover").innerHTML = t ? coverArt(t) : "";
  $("[data-quick=backing]").hidden = !t?.stems?.includes("backing");
  syncQuick();
}
function syncQuick() { $$("[data-quick]").forEach(b => b.setAttribute("aria-pressed", String(!engine.muted[b.dataset.quick]))); }
$("#btnPlay").onclick = () => { if (!state.track) return toast("先にライブラリから曲を選んでください"); engine.toggle(); onEngineChange(); };
$("#btnBack").onclick = () => engine.seek(engine.time - 5);
$("#btnFwd").onclick = () => engine.seek(engine.time + 5);
$("#seek").oninput = e => engine.seek((e.target.value / 1000) * engine.duration);
$("#master").oninput = e => engine.setMaster(e.target.value / 100);
$$("[data-quick]").forEach(b => b.onclick = () => { const s = b.dataset.quick; engine.setMuted(s, !engine.muted[s]); syncQuick(); syncMixer(); });
$("#btnCollapse").onclick = () => $("#app").classList.toggle("collapsed");
$("#globalSearch").oninput = e => { state.query = e.target.value; if (!location.hash.startsWith("#/library")) location.hash = "#/library"; else renderLibraryRows(); };
document.addEventListener("keydown", e => {
  if (e.code === "Space" && !["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(document.activeElement.tagName)) { e.preventDefault(); $("#btnPlay").click(); }
});

let lastSent = 0, lastLine = -2;
function tick() {
  const t = engine.time;
  if (engine.duration) {
    $("#tCur").textContent = mmss(t); $("#tDur").textContent = mmss(engine.duration);
    if (document.activeElement !== $("#seek")) { $("#seek").value = (t / engine.duration) * 1000; syncRange($("#seek")); }
  }
  for (const s of Object.keys(STEMS)) { const m = $(`#lvl-${s}`); if (m) m.style.width = `${engine.level(s) * 100}%`; }
  drawPitch(t);
  const idx = currentLine(t);
  if (idx !== lastLine) { lastLine = idx; highlightLine(idx); }
  fillLine(t, idx);
  const now = performance.now();
  if (now - lastSent > 120) { lastSent = now; live.send({ type: "state", t, playing: engine.playing, line: idx, offset: userOffset() }); }
  requestAnimationFrame(tick);
}

// 音程ガイドは v1.2 では、たたんだ状態が初期設定（v1.5 で旋律の表示と採点をつけて作り直す・DEVLOG #29）
function pitchOpen() { try { return localStorage.getItem("hamoru.pitchOpen") === "1"; } catch { return false; } }
// 音程ガイド帯（v1.0 はメインボーカルの音量の流れを表示。音程の採点は v1.x で追加予定）
const pitchHist = [];
function drawPitch(t) {
  const c = $("#pitchCanvas"); if (!c) return;
  const w = c.clientWidth, h = c.clientHeight;
  if (c.width !== w * 2) { c.width = w * 2; c.height = h * 2; }
  const g = c.getContext("2d"); g.setTransform(2, 0, 0, 2, 0, 0); g.clearRect(0, 0, w, h);
  if (engine.playing) { pitchHist.push(engine.level("lead")); if (pitchHist.length > 240) pitchHist.shift(); }
  const accent = cssVar("--accent") || "#8fd3ff";
  g.strokeStyle = cssVar("--line") || "rgba(170,196,230,.10)"; g.lineWidth = 1;
  for (let y = 0.25; y < 1; y += 0.25) { g.beginPath(); g.moveTo(0, h * y); g.lineTo(w, h * y); g.stroke(); }
  g.beginPath();
  pitchHist.forEach((v, i) => { const x = (i / 240) * w * 0.5, y = h - 4 - v * (h - 8); i ? g.lineTo(x, y) : g.moveTo(x, y); });
  const grad = g.createLinearGradient(0, 0, w * 0.5, 0); grad.addColorStop(0, "transparent"); grad.addColorStop(1, accent);
  g.strokeStyle = grad; g.lineWidth = 2; g.stroke();
  g.fillStyle = accent; g.fillRect(w * 0.5 - 1, 2, 2, h - 4);
}

// ---------- 歌詞 ----------
const userOffset = () => Number(state.track?.lyric_offset || 0);
function currentLine(t) {
  const L = state.lyrics?.lines || [];
  const tt = t + (state.lyrics?.offset || 0) + userOffset();
  let idx = -1;
  for (let i = 0; i < L.length; i++) { if (L[i].time <= tt) idx = i; else break; }
  return idx;
}
// 今の行の中で、歌っている部分まで色を進める（v1.2。行の長さから単純に比例で計算する）
function fillLine(t, idx) {
  const L = state.lyrics?.lines; if (!L || idx < 0) return;
  const el = $(`#lyrics .ly[data-i="${idx}"] .o span`); if (!el) return;
  const tt = t + (state.lyrics?.offset || 0) + userOffset();
  const start = L[idx].time, end = L[idx + 1]?.time ?? start + 5;
  const p = Math.max(0, Math.min(1, (tt - start) / Math.max(0.3, (end - start) * 0.92)));
  el.style.setProperty("--p", `${(p * 100).toFixed(1)}%`);
}
function highlightLine(idx) {
  const box = $("#lyrics"); if (!box) return;
  $$(".ly", box).forEach((el, i) => { el.classList.toggle("cur", i === idx); el.classList.toggle("near", Math.abs(i - idx) === 1); });
  const cur = $(`.ly[data-i="${idx}"]`, box);
  if (cur) box.scrollTo({ top: cur.offsetTop - box.clientHeight / 2 + cur.clientHeight / 2, behavior: "smooth" });
}
async function loadLyrics() {
  if (!state.track) return;
  state.lyrics = await api(`/api/tracks/${state.track.id}/lyrics?lang=${state.settings.language}`);
  live.send({ type: "lyrics", title: state.track.title, artist: state.track.artist, lines: state.lyrics.lines, offset: state.lyrics.offset });
  lastLine = -2;
}

// ---------- ルーター ----------
const routes = { home: viewHome, player: viewPlayer, library: viewLibrary, separate: viewSeparate, live: viewLive, roadmap: viewRoadmap, settings: viewSettings };
async function route() {
  const [name, arg] = (location.hash.replace(/^#\//, "") || "home").split("/");
  $$(".nav a").forEach(a => a.classList.toggle("on", a.dataset.route === name));
  stopPolling();
  await (routes[name] || viewHome)(arg);
  $("#view").focus({ preventScroll: true });
}
window.addEventListener("hashchange", route);
async function refreshTracks() { state.tracks = await api("/api/tracks"); $("#libCount").textContent = state.tracks.length || ""; }
function bindOpen(root) { $$("[data-open]", root).forEach(el => el.onclick = () => openTrack(el.dataset.open)); }
async function openTrack(id) {
  const t = state.tracks.find(x => x.id === id) || await api(`/api/tracks/${id}`);
  if (t.status !== "done") { location.hash = "#/separate"; return toast("この曲はまだ分離中です"); }
  location.hash = `#/player/${id}`;
}
function trackCard(t) {
  const playing = state.track?.id === t.id;
  return `<button class="card${playing ? " playing" : ""}" data-open="${t.id}" aria-label="${esc(t.title)} を開く">
    <div class="cover"><div class="art" style="${coverStyle(t.title)}">${coverArt(t, true)}</div>
      <span class="hover-play" aria-hidden="true">${icon("play")}</span>
      ${t.duration ? `<span class="dur">${mmss(t.duration)}</span>` : ""}${t.key ? `<span class="key">${esc(t.key.label)}</span>` : ""}</div>
    <div class="card-title">${esc(t.title)}</div>
    <div class="card-sub">${esc(t.artist || "アーティスト未設定")} ・ ${MODE_LABEL[t.options?.mode] || ""}</div></button>`;
}

// ---------- ホーム ----------
async function viewHome() {
  await refreshTracks();
  const done = state.tracks.filter(t => t.status === "done");
  $("#view").innerHTML = `
    <section class="hero">
      <div class="eyebrow">${icon("spark")} HAMORU BEAT WORKSPACE</div>
      <h1>伴奏・ハモリ・歌詞、<br>配信の準備をひとつに。</h1>
      <p>曲を入れるだけで、メインの声・ハモリ・伴奏を分けて、キーと BPM も自動で調べます。歌詞は原文と日本語訳を並べて OBS に映せます。処理はすべてこのパソコンの中で完結します。</p>
      <div class="credit">
        <div class="who"><small>開発</small><b>遊星<em>YUSEI</em></b></div>
        <div class="sep"></div>
        <div class="who"><small>バージョン</small><b style="font-size:16px">v${esc(state.system.version)}</b></div>
      </div>
      <div class="hero-actions">
        <a class="btn primary" href="#/separate">${icon("up")}曲を分離する</a>
        <a class="btn" href="#/library">${icon("lib")}ライブラリを開く</a>
      </div>
      <div class="hero-mark" aria-hidden="true"><img src="/assets/icon.svg" alt=""><span class="ys">遊星</span></div>
    </section>
    <div class="section-head"><div><div class="eyebrow">YOUR LIBRARY</div><h2>最近の曲</h2></div>${done.length ? `<a class="btn sm ghost" href="#/library">すべて見る</a>` : ""}</div>
    ${done.length ? `<div class="grid-cards">${done.slice(0, 8).map(trackCard).join("")}</div>`
      : `<div class="box empty">まだ曲がありません。「ローカル分離」で最初の1曲を入れてみましょう。<br><a class="btn primary" style="margin-top:16px" href="#/separate">${icon("up")}曲を分離する</a></div>`}`;
  bindOpen($("#view"));
}

// ---------- ローカル分離 ----------
let pollTimer = null;
function stopPolling() { clearInterval(pollTimer); pollTimer = null; }
async function saveSettings(patch) { state.settings = await api("/api/settings", { json: patch }); }

async function viewSeparate() {
  await refreshTracks();
  const s = state.settings, dev = state.system?.devices || {}, detail = state.sepView === "detail";
  const devLabel = { auto: dev.cuda ? `自動・${dev.gpu_name || "NVIDIA GPU"}` : "自動・CPU", cuda: dev.gpu_name || "NVIDIA GPU", cpu: "CPU" }[s.device];
  $("#view").innerHTML = `
    <div class="page-head">
      <div><div class="eyebrow">${icon("chip")} HAMORU BEAT</div><h1 class="page-title">ローカル分離</h1>
      <p class="page-lead">音声とモデルはこのパソコンの中だけで処理し、インターネットには送りません。モデルは初回だけ自動でダウンロードします。</p></div>
      <div class="head-actions">
        <button class="btn sm ${detail ? "on" : ""}" data-sv="detail">${icon("sliders")}詳細設定</button>
        <button class="btn sm ${detail ? "" : "on"}" data-sv="simple">${icon("spark")}かんたんモード</button>
        <button class="btn sm" id="btnRefresh">${icon("refresh")}状態を更新</button>
      </div>
    </div>
    <div class="sep-layout">
      <div>
        <section class="box drop-box first">
          <h2 class="box-title">${icon("up")}曲を分離する</h2>
          <p class="box-desc" style="margin:0">まず分け方を選び、曲をドラッグしてください。複数の曲もまとめて追加できます（1曲10分まで、MP3・WAV・FLAC・M4A など）。</p>
          <div class="mode-row" role="group" aria-label="分け方" style="margin-top:14px">
            <button class="mode-card" data-mode="harmony" aria-pressed="${s.mode === "harmony"}"><b>ハモリ残し</b><span>メインの声だけ消す。ハモリは伴奏に残る</span></button>
            <button class="mode-card" data-mode="inst" aria-pressed="${s.mode === "inst"}"><b>完全インスト</b><span>声をすべて消す。ハモリが邪魔な曲に</span></button>
            <button class="mode-card" data-mode="three" aria-pressed="${s.mode === "three"}"><b>3トラック<span class="only">Hamoru だけ</span></b><span>メイン・ハモリ・伴奏を分け、ハモリだけ切り替え</span></button>
          </div>
          <div class="drop" id="drop" tabindex="0" role="button" aria-label="音声ファイルを選ぶ">${icon("up")}<b>曲をここにドラッグ、またはクリックして選ぶ</b><span class="muted small">追加するとすぐに分離が始まります</span></div>
          <input type="file" id="file" accept="audio/*,.flac,.m4a" multiple hidden>
          <div class="jobs" id="jobs"></div>
        </section>
        <section class="box settings-box">
          <h2 class="box-title">${icon("spark")}${detail ? "詳細設定" : "かんたんモード"}</h2>
          <p class="box-desc">${detail ? "処理する装置・品質・分け方をそれぞれ選べます。" : "おすすめの設定を選んであります。ほとんどの場合、このままで大丈夫です。"}</p>
          <div class="ready">${icon("check")}準備完了。曲をドラッグしてください</div>
          <div class="set-grid">
            <div class="set"><div class="ck">${icon("check")}</div><div><b>処理する装置</b><span>${esc(devLabel)}</span></div>
              ${detail ? `<div class="seg">${["auto", "cuda", "cpu"].map(d => `<button data-dev="${d}" aria-pressed="${s.device === d}" ${d === "cuda" && !dev.cuda ? "disabled" : ""}>${{ auto: "自動", cuda: "GPU", cpu: "CPU" }[d]}</button>`).join("")}</div>` : ""}</div>
            <div class="set"><div class="ck">${icon("check")}</div><div><b>環境</b><span>${dev.cuda ? "NVIDIA GPU（CUDA）が使えます" : "GPU なし・CPU で処理します（数分）"}</span></div></div>
            <div class="set"><div class="ck">${icon("check")}</div><div><b>品質</b><span>${{ low: "低・速さ優先", medium: "中・バランス（おすすめ）", high: "高・音質優先（RoFormer）" }[s.quality]}</span></div>
              <div class="seg">${["high", "medium", "low"].map(q => `<button data-q="${q}" aria-pressed="${s.quality === q}">${{ low: "低", medium: "中", high: "高" }[q]}</button>`).join("")}</div></div>
            <div class="set"><div class="ck">${icon("check")}</div><div><b>保存先</b><span>Hamoru Beat ／ data ／ library</span></div></div>
          </div>
          <p class="hint">4項目すべてにチェックが付いていれば準備完了です。</p>
        </section>
      </div>
      <aside class="box flow" aria-label="はじめての流れ">
        <div class="flow-head"><b>${icon("map")}はじめての流れ</b><span class="n" id="flowN"></span></div>
        <p class="box-desc" style="margin:4px 0 0">順番に進めると、分離から配信まで終わります。</p>
        <ol id="flow"></ol>
      </aside>
    </div>`;

  $$("[data-sv]").forEach(b => b.onclick = () => { state.sepView = b.dataset.sv; viewSeparate(); });
  $("#btnRefresh").onclick = async () => { state.system = await api("/api/system"); viewSeparate(); };
  $$("[data-mode]").forEach(b => b.onclick = async () => { await saveSettings({ mode: b.dataset.mode }); $$("[data-mode]").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderFlow(); });
  $$("[data-dev]").forEach(b => b.onclick = async () => { await saveSettings({ device: b.dataset.dev }); viewSeparate(); });
  $$("[data-q]").forEach(b => b.onclick = async () => { await saveSettings({ quality: b.dataset.q }); viewSeparate(); });
  const drop = $("#drop"), file = $("#file");
  drop.onclick = () => file.click();
  drop.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); file.click(); } };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); upload([...e.dataTransfer.files]); };
  file.onchange = () => upload([...file.files]);
  renderJobs(); renderFlow();
  pollTimer = setInterval(async () => { await refreshTracks(); renderJobs(); renderFlow(); }, 1500);
}

async function upload(files) {
  if (!files.length) return;
  const fd = new FormData();
  files.forEach(f => fd.append("files", f));
  fd.append("mode", state.settings.mode); fd.append("quality", state.settings.quality); fd.append("device", state.settings.device);
  try {
    const r = await api("/api/separate", { method: "POST", body: fd });
    if (r.created.length) toast(`${r.created.length}曲を分離の順番待ちに追加しました`);
    r.skipped.forEach(s => toast(`${s.file}：${s.reason}`, true));
    await refreshTracks(); renderJobs(); renderFlow();
  } catch (e) { toast(e.message, true); }
}
// 処理した装置と所要時間（DEVLOG #13）
function jobInfo(t) {
  const parts = [];
  if (t.status === "done" && t.engine) parts.push(t.engine.label);
  if (t.status === "done" && t.timings) {
    const total = (t.timings.separation_total || 0) + (t.timings.analysis || 0);
    if (total) parts.push(`${Math.floor(total / 60)}分${Math.round(total % 60)}秒`);
    if (t.worker_reused) parts.push("モデル再利用");
  }
  return parts.length ? ` ・ ${parts.map(esc).join(" ・ ")}` : "";
}
function renderJobs() {
  const box = $("#jobs"); if (!box) return;
  const recent = state.tracks.filter(t => t.status !== "done" || Date.now() / 1000 - t.created_at < 3600).slice(0, 8);
  box.innerHTML = recent.map(t => `
    <div class="job ${t.status === "error" ? "error" : ""}">
      <div><div class="job-title">${esc(t.title)}</div>
      <div class="job-step">${t.status === "error" ? esc(t.error || "エラー") : esc(t.step || "待機中")}${t.key ? ` ・ KEY ${esc(t.key.label)}${t.key.bpm ? ` ・ BPM ${Math.round(t.key.bpm)}` : ""}` : ""}${jobInfo(t)}</div></div>
      <div>${t.status === "done" ? `<button class="btn sm primary" data-open="${t.id}">${icon("play")}再生する</button>` : `<span class="tag ${t.status === "error" ? "amber" : "ice"}">${t.status === "error" ? "失敗" : `${t.progress || 0}%`}</span>`}</div>
      <div class="bar"><i style="width:${t.status === "done" ? 100 : t.progress || 0}%"></i></div>
    </div>`).join("");
  bindOpen(box);
}
function renderFlow() {
  const g = $("#flow"); if (!g) return;
  const dev = state.system?.devices || {}, any = state.tracks.length > 0, done = state.tracks.some(t => t.status === "done");
  const steps = [
    [true, "処理する装置を確認", dev.cuda ? `${dev.gpu_name} で処理します` : "CPU で処理します"],
    [true, "品質を選ぶ", "「中」でほとんどの曲がきれいに分かれます"],
    [true, "分け方を選ぶ", `いまは「${MODE_LABEL[state.settings.mode]}」`],
    [any, "曲を入れる", "ドラッグするだけで処理が始まります"],
    [done, "再生して確かめる", "ミキサーで声と伴奏のバランスを調整"],
    [state.tracks.some(t => t.has_lyrics), "歌詞を追加する", "LRC を貼ると自動でスクロール"],
    [false, "配信に映す", "「配信用歌詞」の URL を OBS へ"],
  ];
  const n = steps.filter(s => s[0]).length, nowIdx = steps.findIndex(s => !s[0]);
  $("#flowN").textContent = `${n} / ${steps.length}`;
  g.innerHTML = steps.map(([ok, t, d], i) => `<li class="${ok ? "done" : ""} ${i === nowIdx ? "now" : ""}"><div><b>${t}</b><span>${d}</span></div></li>`).join("");
}

// ---------- 再生中 ----------
async function viewPlayer(id) {
  if (!id && state.track) id = state.track.id;
  if (!id) {
    await refreshTracks();
    const first = state.tracks.find(t => t.status === "done");
    if (first) { location.hash = `#/player/${first.id}`; return; }
    $("#view").innerHTML = `<div class="box empty">再生できる曲がありません。<br><a class="btn primary" style="margin-top:16px" href="#/separate">${icon("up")}曲を分離する</a></div>`;
    return;
  }
  const t = await api(`/api/tracks/${id}`);
  const isNew = state.track?.id !== t.id;
  state.track = t;
  const k = t.key, fs = t.lyric_fs || 24, color = t.lyric_color && t.lyric_color !== "#8fd3ff" ? t.lyric_color : "";  // 空 = テーマのアクセント色
  $("#view").innerHTML = `
    <div class="player">
      <div class="pl-left">
        <div class="cover pl-cover" style="${coverStyle(t.title)}">${coverArt(t, true)}</div>
        <h1 class="pl-title">${esc(t.title)}</h1>
        <div class="pl-sub"><b>${esc(t.artist || "アーティスト未設定")}</b> ・ ${MODE_LABEL[t.options?.mode] || ""}</div>
        <div class="pl-badges">
          ${k ? `<span class="tag ice" title="平行調は同じ音階なので、ピッチ補正ではどちらを使っても同じ結果になります">KEY ${esc(k.label)} ／ ${esc(k.relative)}</span>${k.bpm ? `<span class="tag">BPM ${Math.round(k.bpm)}</span>` : ""}` : `<button class="tag ice" id="btnAnalyze">キーを解析</button>`}
          <span class="tag">LOCAL ・ HAMORU BEAT</span>
        </div>
        <div class="rec-card"><div class="mic">${icon("mic")}</div><div><b>録音</b><span>伴奏を流しながら録音（v1.x で追加）</span></div><a class="btn sm" href="#/roadmap">予定を見る</a></div>
        <section class="console" aria-label="ミキサー">
          <div class="console-head"><span>HAMORU CONSOLE ／ ミキサー</span><span>3トラック対応</span></div>
          ${t.stems.map((s, i) => `
            <div class="chan" id="ch-${s}">
              <button class="toggle" data-mute="${s}" aria-pressed="true" aria-label="${STEMS[s].name}のオン・オフ"></button>
              <div class="nm"><b>${STEMS[s].name}</b><small>CH-${i + 1} ・ ${s === "inst" && t.options?.mode === "harmony" ? "ハモリ込み" : STEMS[s].sub}</small></div>
              <div class="fd"><input type="range" min="0" max="120" value="${Math.round(engine.levels[s] * 100)}" data-fader="${s}" aria-label="${STEMS[s].name}の音量"><div class="lvl"><i id="lvl-${s}"></i></div></div>
              <div class="pc" id="pc-${s}">${Math.round(engine.levels[s] * 100)}%</div>
            </div>`).join("")}
          <p class="console-note">${t.stems.includes("backing") ? "歌いながらハモリだけを切り替えられます（例：サビだけハモリを入れる）。" : "メインをオフにするとカラオケとして歌えます。"} スペースキーで再生・停止。</p>
        </section>
      </div>
      <section class="ly-panel" aria-label="歌詞">
        <div class="ly-tools">
          <div class="row1">
            <div class="fs"><button id="fsDown" aria-label="文字を小さく">${icon("minus")}</button><span id="fsVal">${fs}px</span><button id="fsUp" aria-label="文字を大きく">${icon("plus")}</button></div>
            ${["", "#e4eaf3", "#e5a56f", "#c9a6ff", "#86dbb4", "#ff9fc4"].map(c => `<button class="swatch" style="background:${c || "var(--accent)"}" data-color="${c}" aria-label="${c ? "文字色" : "文字色：テーマの色"}" aria-pressed="${color === c}"></button>`).join("")}
          </div>
          <div class="row2">
            <button class="btn sm" id="btnFull">${icon("expand")}全画面</button>
            <button class="btn sm" id="btnTranslate">${icon("lang")}${state.settings.language === "zh" ? "中文訳" : "日本語訳"}</button>
            <button class="btn sm" id="btnLyrics">${icon("edit")}歌詞を編集</button>
          </div>
        </div>
        <div class="ly-side">
          <button class="icon-btn" data-off="-0.5" title="歌詞を0.5秒早く">−0.5</button>
          <button class="off" id="offVal" title="歌詞のずれを 0 に戻す" ${userOffset() ? "" : "disabled"}>${fmtOff(userOffset())}</button>
          <button class="icon-btn" data-off="0.5" title="歌詞を0.5秒遅く">+0.5</button>
        </div>
        <div class="ly-scroll" id="lyrics" style="--lyfs:${fs}px;${color ? `--lycolor:${color}` : ""}"></div>
      </section>
      <div class="pitch${pitchOpen() ? " open" : ""}">
        <button class="pitch-toggle" id="pitchToggle" aria-expanded="${pitchOpen()}">${icon("harm")}<span>音程ガイド</span><small>旋律の表示と採点は v1.5 で追加予定</small>${icon("chev")}</button>
        <div class="pitch-body"><canvas id="pitchCanvas" aria-hidden="true"></canvas></div>
      </div>
    </div>`;

  if (isNew) {
    $("#lyrics").innerHTML = `<div class="ly-empty">音声を読み込み中…</div>`;
    pitchHist.length = 0;
    try { await engine.load(t); } catch (e) { toast("音声を読み込めませんでした: " + e.message, true); }
  }
  updateNowPlaying();
  await loadLyrics(); renderLyrics(); syncMixer();

  const persist = patch => api(`/api/tracks/${t.id}`, { method: "PATCH", json: patch }).catch(() => {});
  $$("[data-fader]").forEach(f => f.oninput = () => { const s = f.dataset.fader; engine.setLevel(s, f.value / 100); $(`#pc-${s}`).textContent = `${f.value}%`; });
  $$("[data-mute]").forEach(b => b.onclick = () => { const s = b.dataset.mute; engine.setMuted(s, !engine.muted[s]); syncMixer(); syncQuick(); });
  const setFs = d => { const v = Math.max(16, Math.min(40, (Number(t.lyric_fs) || 24) + d)); t.lyric_fs = v; $("#lyrics").style.setProperty("--lyfs", v + "px"); $("#fsVal").textContent = v + "px"; persist({ lyric_fs: v }); };
  $("#fsUp").onclick = () => setFs(2); $("#fsDown").onclick = () => setFs(-2);
  $$("[data-color]").forEach(b => b.onclick = () => { t.lyric_color = b.dataset.color; if (b.dataset.color) $("#lyrics").style.setProperty("--lycolor", b.dataset.color); else $("#lyrics").style.removeProperty("--lycolor"); $$("[data-color]").forEach(x => x.setAttribute("aria-pressed", String(x === b))); persist({ lyric_color: b.dataset.color }); });
  const setOff = v => { t.lyric_offset = Math.round(v * 10) / 10; $("#offVal").textContent = fmtOff(t.lyric_offset); $("#offVal").disabled = !t.lyric_offset; lastLine = -2; persist({ lyric_offset: t.lyric_offset }); };
  $$("[data-off]").forEach(b => b.onclick = () => setOff(userOffset() + Number(b.dataset.off)));
  $("#offVal").onclick = () => setOff(0);
  $("#pitchToggle").onclick = () => {
    const open = !pitchOpen();
    try { localStorage.setItem("hamoru.pitchOpen", open ? "1" : "0"); } catch {}
    $(".pitch").classList.toggle("open", open); $("#pitchToggle").setAttribute("aria-expanded", String(open));
  };
  $("#btnFull").onclick = () => $(".ly-panel").requestFullscreen?.();
  $("#btnLyrics").onclick = editLyrics;
  $("#btnTranslate").onclick = translateLyrics;
  $("#btnAnalyze")?.addEventListener("click", async () => { toast("キーを解析しています…"); try { await api(`/api/tracks/${t.id}/analyze`, { method: "POST" }); viewPlayer(t.id); } catch (e) { toast(e.message, true); } });
}
const fmtOff = v => `${v >= 0 ? "+" : ""}${v.toFixed(1)}s`;
function syncMixer() { $$("[data-mute]").forEach(b => { const s = b.dataset.mute; b.setAttribute("aria-pressed", String(!engine.muted[s])); $(`#ch-${s}`)?.classList.toggle("off", !!engine.muted[s]); }); }

function renderLyrics() {
  const box = $("#lyrics"); if (!box) return;
  const L = state.lyrics;
  if (!L?.has_lyrics) {
    box.innerHTML = `<div class="ly-empty"><div><p>この曲にはまだ歌詞がありません。</p><button class="btn primary" id="addLy">${icon("edit")}歌詞を追加する</button></div></div>`;
    $("#addLy").onclick = editLyrics; return;
  }
  box.innerHTML = L.lines.map((l, i) => `<div class="ly" data-i="${i}" data-t="${l.time}"><span class="ts">[${mmss(l.time)}]</span><div class="tx"><div class="o"><span>${esc(l.text) || "♪"}</span></div>${l.translation && l.translation !== l.text ? `<div class="t">${esc(l.translation)}</div>` : ""}</div></div>`).join("");
  $$(".ly", box).forEach(el => el.onclick = () => engine.seek(Number(el.dataset.t) - (L.offset || 0) - userOffset() + 0.01));
  lastLine = -2;
}
function modal(html) { const m = $("#modal"); m.innerHTML = html; m.showModal(); return m; }
function editLyrics() {
  const t = state.track;
  const m = modal(`<h3>歌詞を編集</h3><p class="muted small">LRC 形式（[00:12.34]歌詞）で貼り付けてください。同じ時刻の行が2行続くと、2行目は訳として表示されます。</p>
    <textarea id="lrcText" placeholder="[00:12.50]Emm racks on racks&#10;[00:15.20]Now they put the eyes on me"></textarea>
    <div class="modal-actions"><button class="btn" id="mCancel">キャンセル</button><button class="btn primary" id="mSave">保存する</button></div>`);
  if (state.lyrics?.has_lyrics) $("#lrcText").value = state.lyrics.lines.map(l => `[${String(Math.floor(l.time / 60)).padStart(2, "0")}:${(l.time % 60).toFixed(2).padStart(5, "0")}]${l.text}`).join("\n");
  $("#mCancel").onclick = () => m.close();
  $("#mSave").onclick = async () => {
    try { await api(`/api/tracks/${t.id}/lyrics`, { method: "PUT", json: { lrc: $("#lrcText").value } }); m.close(); await loadLyrics(); renderLyrics(); toast("歌詞を保存しました"); }
    catch (e) { toast(e.message, true); }
  };
}
async function translateLyrics() {
  const t = state.track, lang = state.settings.language;
  if (!state.lyrics?.has_lyrics) return toast("先に歌詞を追加してください");
  if (state.system?.translation_ready) {
    toast("歌詞を翻訳しています…");
    try { await api(`/api/tracks/${t.id}/translation`, { json: { lang } }); await loadLyrics(); renderLyrics(); toast("訳詞を追加しました"); }
    catch (e) { toast(e.message, true); }
    return;
  }
  const m = modal(`<h3>訳詞を追加</h3><p class="muted small">自動翻訳を使うには「設定」で API キーを入力してください。ここに訳詞を1行ずつ貼り付けることもできます（歌詞の行と同じ順番）。</p>
    <textarea id="trText"></textarea>
    <div class="modal-actions"><a class="btn" href="#/settings" id="mGo">設定を開く</a><button class="btn primary" id="mSave">保存する</button></div>`);
  $("#mGo").onclick = () => m.close();
  $("#mSave").onclick = async () => {
    try { await api(`/api/tracks/${t.id}/translation`, { json: { lang, text: $("#trText").value } }); m.close(); await loadLyrics(); renderLyrics(); toast("訳詞を保存しました"); }
    catch (e) { toast(e.message, true); }
  };
}

// ---------- ライブラリ ----------
async function viewLibrary() {
  await refreshTracks();
  $("#view").innerHTML = `
    <div class="page-head"><div><div class="eyebrow">${icon("lib")} YOUR LIBRARY</div><h1 class="page-title">ライブラリ</h1>
      <p class="page-lead">分離した曲は Hamoru Beat フォルダの data に保存されています。</p></div>
      <a class="btn primary" href="#/separate">${icon("up")}曲を追加</a></div>
    <div class="box" style="padding:6px 8px"><table class="lib"><thead><tr><th>曲</th><th>長さ</th><th>キー</th><th>BPM</th><th>分け方</th><th>状態</th><th></th></tr></thead><tbody id="libBody"></tbody></table></div>`;
  renderLibraryRows();
}
function renderLibraryRows() {
  const body = $("#libBody"); if (!body) return;
  const q = state.query.toLowerCase();
  const rows = state.tracks.filter(t => !q || `${t.title} ${t.artist}`.toLowerCase().includes(q));
  body.innerHTML = rows.length ? rows.map(t => `<tr>
    <td><div class="t-title"><div class="cover mini" style="${coverStyle(t.title)}">${coverArt(t)}</div><div><b>${esc(t.title)}</b><div class="muted small">${esc(t.artist || "—")}</div></div></div></td>
    <td class="muted">${t.duration ? mmss(t.duration) : "—"}</td><td>${t.key ? esc(t.key.label) : "—"}</td><td>${t.key?.bpm ? Math.round(t.key.bpm) : "—"}</td><td>${MODE_LABEL[t.options?.mode] || "—"}</td>
    <td>${t.status === "done" ? `<span class="tag ok">完了</span>` : t.status === "error" ? `<span class="tag amber">失敗</span>` : `<span class="tag ice">${t.progress || 0}%</span>`}</td>
    <td style="text-align:right;white-space:nowrap">${t.status === "done" ? `<button class="btn sm" data-open="${t.id}">${icon("play")}再生</button>` : ""} <button class="btn sm ghost" data-del="${t.id}" aria-label="${esc(t.title)} を削除">削除</button></td></tr>`).join("")
    : `<tr><td colspan="7" class="empty">${q ? `「${esc(state.query)}」に一致する曲はありません` : "まだ曲がありません"}</td></tr>`;
  bindOpen(body);
  $$("[data-del]", body).forEach(b => b.onclick = () => {
    const t = state.tracks.find(x => x.id === b.dataset.del);
    const m = modal(`<h3>「${esc(t.title)}」を削除しますか？</h3><p class="muted">分離したトラックと歌詞もまとめて削除されます。元には戻せません。</p><div class="modal-actions"><button class="btn" id="mNo">やめる</button><button class="btn primary" id="mYes">削除する</button></div>`);
    $("#mNo").onclick = () => m.close();
    $("#mYes").onclick = async () => { await api(`/api/tracks/${t.id}`, { method: "DELETE" }); if (state.track?.id === t.id) { engine.stop(true); state.track = null; updateNowPlaying(); } m.close(); await refreshTracks(); renderLibraryRows(); toast("削除しました"); };
  });
}

// ---------- 配信用歌詞 ----------
async function viewLive() {
  const L = state.settings.live, url = `${location.origin}/live`, vertical = L.orientation === "vertical";
  $("#view").innerHTML = `
    <div class="page-head">
      <div><div class="eyebrow">${icon("live")} LIVE LYRICS</div><h1 class="page-title">配信用歌詞</h1>
      <p class="page-lead">OBS や配信ソフトに重ねる歌詞画面です。背景は透明、6種類のスタイル、横書き・縦書きに対応。再生画面と自動で連動します。</p></div>
      <div class="head-actions">
        <span class="live-status ${state.track ? "on" : ""}"><i></i>${state.track ? `連動中：${esc(state.track.title)}` : "曲を再生すると連動します"}</span>
        <a class="btn primary" href="/live" target="_blank" rel="noopener">${icon("ext")}歌詞画面を開く</a>
      </div>
    </div>
    <div class="live-layout">
      <div>
        <div class="ori" role="group" aria-label="向き">
          <button data-ori="horizontal" aria-pressed="${!vertical}"><span class="ic">≡</span><span><b>横書き字幕</b><span>16:9 の通常配信向け</span></span></button>
          <button data-ori="vertical" aria-pressed="${vertical}"><span class="ic">⫴</span><span><b>縦書き字幕</b><span>9:16 の縦長配信向け</span></span></button>
        </div>
        <div class="preview ${vertical ? "vertical" : ""}"><span class="badge">リアルタイムプレビュー ・ ${vertical ? "1080×1920" : "1920×1080"}</span><iframe src="/live?preview=1" title="歌詞のプレビュー"></iframe></div>
        <div class="preview-foot"><span>${state.track ? `表示中：${esc(state.track.title)}` : "曲が未選択のため、サンプル歌詞を表示しています"}</span><span>文字の位置はスタイルごとに最適化されています</span></div>
        <div class="preset-bar">
          <div class="txt"><b>プリセット</b><span>スタイル・色・大きさをまとめて保存</span></div>
          <div class="list" id="presets"></div>
          <input type="text" id="presetName" placeholder="プリセット名"><button class="btn sm" id="presetSave">今の設定を保存</button>
        </div>
      </div>
      <aside class="conn">
        <section class="box">
          <h2 class="box-title">${icon("live")}OBS Studio</h2>
          <ul class="conn-step">
            <li>ソースの <b>＋</b> → <b>ブラウザ</b> を選ぶ</li>
            <li>下の URL を貼り付け、幅 <b>${vertical ? "1080" : "1920"}</b>・高さ <b>${vertical ? "1920" : "1080"}</b></li>
            <li>背景は最初から透明なので、そのまま重なります</li>
          </ul>
          <div class="url-box"><code>${url}</code><button class="btn sm" id="copyUrl">${icon("copy")}コピー</button></div>
          <div class="conn-actions"><a class="btn sm" href="/live" target="_blank" rel="noopener">${icon("ext")}ブラウザで確認</a></div>
        </section>
        <section class="box">
          <h2 class="box-title">${icon("disc")}そのほかの配信ソフト</h2>
          <ul class="conn-step" style="margin:0">
            <li>上の URL をブラウザで開き、<b>ウィンドウキャプチャ</b>で取り込む</li>
            <li>背景を抜くときは <b>クロマキー</b> を使う</li>
          </ul>
        </section>
        <section class="box look">
          <h2 class="box-title">${icon("sliders")}見た目</h2>
          <div class="row"><span>文字の大きさ</span><input type="range" min="28" max="96" value="${L.font_size}" id="lvSize" aria-label="文字の大きさ"></div>
          <div class="row"><span>文字の色</span><input type="color" value="${L.primary}" id="lvPrimary" aria-label="文字の色"></div>
          <div class="row"><span>光る色</span><input type="color" value="${L.accent}" id="lvAccent" aria-label="光る色"></div>
          <div class="row"><span>訳を表示（${state.settings.language === "zh" ? "中文" : "日本語"}）</span><button class="toggle" id="lvTr" aria-pressed="${L.show_translation}" aria-label="訳を表示"></button></div>
          <div class="row"><span>曲名を表示</span><button class="toggle" id="lvTitle" aria-pressed="${L.show_title}" aria-label="曲名を表示"></button></div>
        </section>
      </aside>
    </div>
    <section class="box styles-box">
      <div class="styles-head"><h2 class="box-title" style="margin:0">${icon("spark")}字幕スタイル</h2><span>6種類 ・ クリックで切り替え</span></div>
      ${LIVE_STYLES.map(g => `<div class="group-label">${g.group}</div><div class="styles">${g.items.map(s => `<button class="style-card" data-style="${s.id}" aria-pressed="${L.style === s.id}"><div class="sample st-${s.id}"><span>唄いたい夜</span></div><b>${s.name}</b><span>${s.desc}</span></button>`).join("")}</div>`).join("")}
    </section>`;

  const setLive = async patch => { state.settings = await api("/api/settings", { json: { live: patch } }); return state.settings.live; };
  $$("[data-style]").forEach(b => b.onclick = async () => { await setLive({ style: b.dataset.style }); $$("[data-style]").forEach(x => x.setAttribute("aria-pressed", String(x === b))); });
  $$("[data-ori]").forEach(b => b.onclick = async () => { await setLive({ orientation: b.dataset.ori }); viewLive(); });
  let tmr;
  const debounced = patch => { clearTimeout(tmr); tmr = setTimeout(() => setLive(patch), 120); };
  $("#lvSize").oninput = e => debounced({ font_size: Number(e.target.value) });
  $("#lvPrimary").oninput = e => debounced({ primary: e.target.value });
  $("#lvAccent").oninput = e => debounced({ accent: e.target.value });
  for (const [id, key] of [["#lvTr", "show_translation"], ["#lvTitle", "show_title"]]) {
    $(id).onclick = async () => { const v = $(id).getAttribute("aria-pressed") !== "true"; $(id).setAttribute("aria-pressed", String(v)); await setLive({ [key]: v }); };
  }
  $("#copyUrl").onclick = async () => { try { await navigator.clipboard.writeText(url); toast("URL をコピーしました"); } catch { toast("コピーできませんでした。手動で選択してください", true); } };
  const renderPresets = () => {
    const P = state.settings.live_presets || {};
    $("#presets").innerHTML = Object.keys(P).length ? Object.keys(P).map(n => `<button class="tag ice" data-preset="${esc(n)}">${esc(n)}</button>`).join("") : `<span class="muted small">まだありません</span>`;
    $$("[data-preset]").forEach(b => b.onclick = async () => { await setLive(P[b.dataset.preset]); toast(`「${b.dataset.preset}」を適用しました`); viewLive(); });
  };
  $("#presetSave").onclick = async () => {
    const n = $("#presetName").value.trim(); if (!n) return toast("プリセット名を入力してください", true);
    state.settings = await api("/api/settings", { json: { live_presets: { ...(state.settings.live_presets || {}), [n]: { ...state.settings.live } } } });
    renderPresets(); toast(`「${n}」を保存しました`);
  };
  renderPresets();
}

// ---------- ロードマップ ----------
const ROADMAP = [
  { phase: "v1.0 ― 第1期（リリース済み）", note: "配信で使える最小セット", items: [
    ["done", "ローカル音源分離", "GPU / CPU 自動判定、品質3段階、ドラッグで一括処理"],
    ["done", "3つの分け方", "ハモリ残し・完全インスト・3トラック（メイン／ハモリ／伴奏）"],
    ["done", "ミキサー", "トラックごとの音量・オン/オフ・レベルメーター"],
    ["done", "キー・BPM 自動解析", "分離後の伴奏から推定。曲データベースに頼らない"],
    ["done", "歌詞の同期表示", "LRC 読み込み、±0.5秒の補正、文字サイズ・色"],
    ["done", "日本語訳／中文訳", "AI 翻訳（API キー）または手入力。曲ごとに保存"],
    ["done", "配信用歌詞オーバーレイ", "OBS 対応、透明背景、横／縦、6スタイル、プリセット"],
  ]},
  { phase: "v1.x ― 第2期", note: "歌う体験を良くする（1バージョンに1〜3つ）", items: [
    ["done", "v1.1 独立したアプリ画面", "ブラウザではなく専用ウィンドウで起動"],
    ["done", "v1.1 分離の高速化", "2分16秒の曲で 99秒 → 25秒。モデルを曲をまたいで使い回す"],
    ["done", "v1.2 テーマカラー", "アクセント色6種類 × ダーク／ライト"],
    ["done", "v1.2 画面と一体のタイトルバー", "最小化・最大化・閉じるを上部バーに入れる"],
    ["done", "v1.2 画面の磨き込み", "押したときの反応、ジャケット表示、歌詞の見せ方、新しいロゴ"],
    ["plan", "v1.3 表示言語の切り替え", "画面の文字を日本語・中文から選べる"],
    ["plan", "v1.3 歌詞とジャケットの取り込み", "歌声を聞き取って歌詞の時間を合わせる。同じ曲のジャケットも探して付け替え"],
    ["plan", "v1.3 ふりがな表示", "日本語の歌詞に読みがなを自動で付ける"],
    ["plan", "v1.4 かんたんインストール", "インストーラー＋推論環境の自動ダウンロード"],
    ["plan", "v1.5 音程ガイド・採点／録音", "分離したボーカルとマイクの声を比べる。伴奏を流しながら録音"],
    ["plan", "v1.6 パート別のハモリ切り替え・字幕スタイル・背景画像", "区間ごとにハモリを予約。スタイル20種類以上"],
    ["plan", "v1.7 スマホをリモコンに", "QR コードを読むだけで、配信中にスマホから操作"],
  ]},
  { phase: "v2.x ― 第3期", note: "配信ツールとして仕上げる", items: [
    ["plan", "高音質出力", "WASAPI 排他モード、24bit / 192kHz"],
    ["plan", "デスクトップ歌詞・ショートカット", "配信中にキー操作だけでハモリやトラックを切り替え"],
    ["plan", "UI の英語対応", "日本語・中文に English を追加"],
    ["plan", "スマホで練習", "分離した伴奏と歌詞をスマホに送り、外でも練習"],
  ]},
];
function viewRoadmap() {
  const tag = s => s === "done" ? `<span class="tag ok">✅ 開発完了</span>` : s === "wip" ? `<span class="tag ice">🚧 開発中</span>` : `<span class="tag">📋 開発予定</span>`;
  $("#view").innerHTML = `
    <div class="page-head"><div><div class="eyebrow">${icon("map")} ROADMAP</div><h1 class="page-title">開発ロードマップ</h1><p class="page-lead">Hamoru Beat は少しずつ育てていくアプリです。各バージョンのテスト結果と振り返りは GitHub の docs/releases、改善の経緯は docs/DEVLOG.md に記録しています。</p></div></div>
    <div class="rm-legend">${tag("done")}${tag("wip")}${tag("plan")}</div>
    ${ROADMAP.map(p => `<section class="rm-phase"><h3>${p.phase}</h3><div class="muted small">${p.note}</div>
      <div class="rm-list">${p.items.map(([s, t, d]) => `<div class="rm-item">${tag(s)}<b>${t}</b><span>${d}</span></div>`).join("")}</div></section>`).join("")}`;
}

// ---------- 設定 ----------
let settingsTab = "general";
async function viewSettings() {
  const s = state.settings, sys = state.system;
  const tabs = { general: "一般", translate: "翻訳", device: "処理環境", about: "このアプリについて" };
  const body = {
    general: `<section class="box"><h2 class="box-title">${icon("spark")}見た目</h2><p class="box-desc">画面の明るさとアクセント色を選べます。アクセント色は、選択中の項目・主なボタン・オンになっているスイッチなどに使われます。</p>
      <div class="theme-row"><span class="theme-lab">明るさ</span><div class="seg"><button data-mode="dark" aria-pressed="${(s.theme?.mode || "dark") === "dark"}">ダーク</button><button data-mode="light" aria-pressed="${s.theme?.mode === "light"}">ライト</button></div></div>
      <div class="theme-row"><span class="theme-lab">アクセント色</span><div class="accents">${ACCENTS.map(([k, name, c]) => `<button class="accent-opt" data-accent="${k}" aria-pressed="${(s.theme?.accent || "sakura") === k}" style="--sw:${c}"><i></i><span>${name}</span></button>`).join("")}</div></div></section>
      <section class="box"><h2 class="box-title">${icon("expand")}起動時のウィンドウの大きさ</h2><p class="box-desc">アプリを開いたときの幅と高さです。使っている途中は自由に変えられますが、その大きさは覚えません。次に起動したときから反映されます。</p>
      <div class="theme-row"><span class="theme-lab">大きさ</span><div class="seg"><button data-winmode="auto" aria-pressed="${(s.window?.mode || "auto") === "auto"}">自動（画面に合わせる）</button><button data-winmode="fixed" aria-pressed="${s.window?.mode === "fixed"}">指定する</button></div></div>
      <div class="theme-row win-fixed" ${s.window?.mode === "fixed" ? "" : "hidden"}><span class="theme-lab">幅 × 高さ</span>
        <div class="win-size"><select id="winPreset" aria-label="よく使う大きさ"><option value="">よく使う大きさから選ぶ</option>${[[1280, 800], [1366, 768], [1440, 900], [1600, 900], [1600, 1000], [1920, 1080]].map(([w, h]) => `<option value="${w}x${h}">${w} × ${h}</option>`).join("")}</select>
          <label class="num"><small>幅</small><input type="number" id="winW" min="1100" max="3840" step="10" value="${s.window?.width || 1440}" aria-label="幅"><small>px</small></label><span class="x">×</span><label class="num"><small>高さ</small><input type="number" id="winH" min="700" max="2160" step="10" value="${s.window?.height || 900}" aria-label="高さ"><small>px</small></label></div></div>
      <div class="theme-row win-fixed set-actions" ${s.window?.mode === "fixed" ? "" : "hidden"}><span class="theme-lab"></span><div class="win-btns"><button class="btn sm" id="winCurrent" ${window.pywebview?.api ? "" : "hidden"}>今の大きさを使う</button><button class="btn sm primary" id="winSave">保存</button></div></div></section>
      <section class="box"><h2 class="box-title">${icon("lang")}訳詞の言語</h2><p class="box-desc">再生画面と配信用歌詞の両方に反映されます。訳は曲ごとに保存され、切り替えても消えません。</p>
      <div class="theme-row"><span class="theme-lab">表示する訳</span><div class="seg"><button data-lang="ja" aria-pressed="${s.language === "ja"}">日本語（原文＋日本語訳）</button><button data-lang="zh" aria-pressed="${s.language === "zh"}">中文（原文＋中文翻译）</button></div></div></section>`,
    translate: `<section class="box"><h2 class="box-title">${icon("spark")}自動翻訳（Claude API）</h2><p class="box-desc">API キーはこのパソコンの data/settings.json にだけ保存されます。翻訳するときだけ、歌詞の文字が Anthropic の API に送られます。キーがなくても、訳詞の手入力は使えます。</p>
      <div class="theme-row"><span class="theme-lab">API キー</span><div class="key-row"><input type="password" id="apiKey" placeholder="${s.has_api_key ? "保存済み（変更する場合のみ入力）" : "sk-ant-…"}" autocomplete="off"><button class="btn primary" id="saveKey">保存</button>${s.has_api_key ? `<button class="btn ghost" id="delKey">削除</button>` : ""}</div></div>
      <div class="theme-row"><span class="theme-lab">状態</span><span>${sys?.translation_ready ? `<span class="tag ok">使えます</span>` : `<span class="tag">未設定</span>`}</span></div></section>`,
    device: `<section class="box"><h2 class="box-title">${icon("chip")}処理環境</h2>
      <div class="srow"><span>GPU</span><span class="muted">${sys?.devices?.cuda ? esc(sys.devices.gpu_name || "NVIDIA GPU") : "見つかりません（CPU で処理）"}</span></div>
      <div class="srow"><span>保存先</span><span class="muted">Hamoru Beat ／ data</span></div>
      <div class="srow"><span>分離エンジン</span><span class="muted">audio-separator（UVR / RoFormer モデル）</span></div>
      <div class="srow"><span>キー解析</span><span class="muted">librosa ＋ Krumhansl–Schmuckler 法</span></div></section>`,
    about: `<section class="box"><h2 class="box-title"><span class="title-logo"><img src="/assets/icon.svg" alt=""></span>Hamoru Beat v${esc(sys?.version || "")}</h2>
      <p class="box-desc">歌配信をする自分自身の不便さから作り始めた、個人制作のオープンソースです。</p>
      <div class="theme-row"><span class="theme-lab">開発</span><span>遊星（YUSEI）</span></div>
      <div class="theme-row"><span class="theme-lab">ソースコード</span><a class="link" href="https://github.com/kyouki0104/hamoru-beat" target="_blank" rel="noopener">github.com/kyouki0104/hamoru-beat</a></div>
      <div class="theme-row"><span class="theme-lab">使っている技術</span><span class="muted">音源分離に audio-separator（MIT）と Ultimate Vocal Remover コミュニティのモデル、解析に librosa（ISC）</span></div>
      <div class="theme-row"><span class="theme-lab">対応していないもの</span><span class="muted">配信サービスの暗号化された音源</span></div></section>`,
  };
  $("#view").innerHTML = `<div class="settings">
    <div class="settings-head"><div><h1 class="page-title">設定</h1><p class="page-lead">よく使う設定をまとめています。</p></div><span class="tag">v${esc(sys?.version || "")}</span></div>
    <div class="tabs" role="tablist">${Object.entries(tabs).map(([k, v]) => `<button data-tab="${k}" aria-pressed="${settingsTab === k}">${v}</button>`).join("")}</div>
    ${body[settingsTab]}</div>`;
  $$("[data-tab]").forEach(b => b.onclick = () => { settingsTab = b.dataset.tab; viewSettings(); });
  const setTheme = async patch => { const theme = { ...(s.theme || {}), ...patch }; applyTheme(theme); await saveSettings({ theme }); viewSettings(); };
  $$("[data-mode]").forEach(b => b.onclick = () => setTheme({ mode: b.dataset.mode }));
  $$(".accent-opt").forEach(b => b.onclick = () => setTheme({ accent: b.dataset.accent }));
  const saveWin = async patch => { await saveSettings({ window: { ...(s.window || {}), ...patch } }); };
  $$("[data-winmode]").forEach(b => b.onclick = async () => { await saveWin({ mode: b.dataset.winmode }); viewSettings(); });
  $("#winPreset")?.addEventListener("change", e => { const [w, h] = e.target.value.split("x"); if (w) { $("#winW").value = w; $("#winH").value = h; } });
  $("#winCurrent")?.addEventListener("click", async () => { const [w, h] = await window.pywebview.api.get_size(); $("#winW").value = w; $("#winH").value = h; });
  $("#winSave")?.addEventListener("click", async () => {
    const w = Math.max(1100, Math.min(3840, Number($("#winW").value) || 1440)), h = Math.max(700, Math.min(2160, Number($("#winH").value) || 900));
    await saveWin({ mode: "fixed", width: w, height: h }); toast(`次の起動から ${w} × ${h} で開きます`); viewSettings();
  });
  $$("[data-lang]").forEach(b => b.onclick = async () => { await saveSettings({ language: b.dataset.lang }); viewSettings(); toast("訳詞の言語を変更しました"); if (state.track) loadLyrics(); });
  $("#saveKey")?.addEventListener("click", async () => {
    const v = $("#apiKey").value.trim(); if (!v) return toast("API キーを入力してください", true);
    await saveSettings({ anthropic_api_key: v }); state.system = await api("/api/system"); toast("API キーを保存しました"); viewSettings();
  });
  $("#delKey")?.addEventListener("click", async () => { await saveSettings({ anthropic_api_key: "" }); state.system = await api("/api/system"); toast("API キーを削除しました"); viewSettings(); });
}

// ---------- 起動 ----------
(async function boot() {
  try { [state.settings, state.system] = await Promise.all([api("/api/settings"), api("/api/system")]); }
  catch { $("#view").innerHTML = `<div class="box empty">サーバーに接続できません。run.py が起動しているか確認してください。</div>`; return; }
  applyTheme(state.settings.theme);
  setupAppWindow();  // pywebviewready が先に来ていた場合
  const d = state.system.devices;
  $("#deviceChip").innerHTML = `<div class="avatar">${icon("chip")}</div><div><b>${d.cuda ? "GPU で処理" : "CPU で処理"}</b><span>${esc(d.cuda ? d.gpu_name || "NVIDIA GPU" : "GPU なし")}</span></div>`;
  live.connect(); engine.setMaster(0.85);
  await refreshTracks(); await route();
  requestAnimationFrame(tick);
})();
