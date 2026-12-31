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
const MODE_LABEL = { harmony: "ハモリ残し", inst: "完全インスト", three: "3トラック分離", import: "取り込んだ曲" };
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

// 画面で起きたエラーを data/logs/client.log に残す（アプリの窓では開発ツールが開けないため・DEVLOG #70）
const reported = new Set();
function reportError(where, err) {
  const msg = `${where}: ${err?.stack || err?.message || err}`.slice(0, 2000);
  if (reported.has(msg) || reported.size > 30) return; reported.add(msg);
  fetch("/api/client-log", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ msg, page: location.hash }) }).catch(() => {});
}
window.addEventListener("error", e => reportError("error", e.error || e.message));
window.addEventListener("unhandledrejection", e => reportError("promise", e.reason));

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
  if (t?.has_cover) return `<img class="cover-img" src="/api/tracks/${t.id}/cover?v=${t.cover_rev || 0}" alt="" loading="lazy">`;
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
const state = { settings: null, system: null, tracks: [], track: null, lyrics: null, sepView: "simple", query: "", liveClients: 0,
  playlists: [], plFilter: "all", picked: new Set() };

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
    this.buffers = {};  // ミュートは前の曲のまま（v2.1・DEVLOG #94）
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
  setLevel(s, v) { this.levels[s] = v; this.applyGain(s); savePlayback({ levels: { [s]: v } }); }
  setMuted(s, m) { this.muted[s] = m; this.applyGain(s); savePlayback({ muted: { [s]: m } }); }
  setMaster(v) { this.ensureCtx(); this.master.gain.value = v; savePlayback({ master: v }); }
  level(s) {
    const a = this.analysers[s]; if (!a || !this.playing) return 0;
    const d = new Float32Array(a.fftSize); a.getFloatTimeDomainData(d);
    let p = 0; for (const x of d) p = Math.max(p, Math.abs(x));
    return Math.min(1, p * 1.15);
  }
}
let engine = new Engine();

function savePlayback(json) { api("/api/playback", { json }).catch(() => {}); }  // Web Audio で鳴らしているときの音量の記憶（v2.1）
// v1.6：Python 側で再生するエンジン（高音質・出力先を選べる・DEVLOG #80）。Engine と同じ使い方。
// 音は Python（sounddevice）が出し、画面は位置を問い合わせて、その間を自分の時計でなめらかにつなぐ。
class NativeEngine {
  constructor() {
    this.buffers = {}; this.playing = false; this.duration = 0;
    this.levels = { lead: 1, backing: 1, inst: 0.85 }; this.muted = {};
    this.peaks = {}; this.pos = 0; this.at = performance.now(); this.loadNo = 0;
    this.q = Promise.resolve();
    this.poll();
  }
  get time() { return this.playing ? Math.min(this.duration, this.pos + (performance.now() - this.at) / 1000) : this.pos; }
  setPos(t) { this.pos = Math.max(0, Math.min(t, this.duration || t)); this.at = performance.now(); }
  cmd(json) {
    this.busy = (this.busy || 0) + 1;  // 操作の返事が来るまで、問い合わせの結果で上書きしない
    this.q = this.q.then(() => api("/api/player/cmd", { json })).then(st => { this.busy--; if (st && !this.busy) this.sync(st, 0); })
      .catch(e => { this.busy--; toast("再生の操作に失敗しました: " + e.message, true); });
  }
  // Python 側が次の曲へ進んだとき、画面もその曲に合わせる（v2.1・DEVLOG #94）
  async follow(st) {
    const no = ++this.loadNo;
    this.following = true;
    try {
      const t = await api(`/api/tracks/${st.track_id}`);
      if (no !== this.loadNo) return;
      const onPlayer = location.hash.startsWith("#/player/");
      state.track = t; pitchHist.length = 0;
      this.buffers = Object.fromEntries(st.stems.map(s => [s, true])); this.duration = st.duration;
      this.playing = !!st.playing; this.setPos(st.time);
      updateNowPlaying(); await loadLyrics(); onEngineChange();
      if (onPlayer && state.track?.id === t.id) location.hash = `#/player/${t.id}`;
    } finally { this.following = false; }
  }
  sync(st, rtt) {
    if (this.following) return;
    if (st.track_id && state.track && st.track_id !== state.track.id && Object.keys(this.buffers).length) { this.follow(st).catch(() => {}); return; }
    if (st.track_id && !this.buffers[st.stems?.[0]]) return;  // 別の曲を読み込み中
    this.peaks = st.levels || {};
    if (st.prefs) this.adopt(st.prefs);
    const was = this.playing;
    this.playing = !!st.playing;
    const est = st.time + (st.playing ? rtt / 2000 : 0), diff = est - this.time;
    if (!this.playing || Math.abs(diff) > 0.15) this.setPos(est);
    else this.pos += diff * 0.3;  // 少しずつ合わせて、歌詞がガクッと動かないように
    if (was !== this.playing) onEngineChange();
  }
  // ショートカットやトレイで変えた音量・ミュートを画面に合わせる（v2.2・DEVLOG #95）
  adopt(p) {
    const muted = Object.keys(STEMS).some(s => !!this.muted[s] !== !!p.muted[s]);
    for (const s of Object.keys(STEMS)) this.muted[s] = !!p.muted[s];
    if (muted) { syncQuick(); syncMixer(); }
    const m = $("#master"), v = Math.round(p.master * 100);
    if (m && document.activeElement !== m && Number(m.value) !== v) { m.value = v; syncRange(m); }
  }
  async poll() {
    const t0 = performance.now();
    try { if (Object.keys(this.buffers).length && !this.busy) { const st = await api("/api/player"); if (!this.busy) this.sync(st, performance.now() - t0); } } catch {}
    setTimeout(() => this.poll(), this.playing ? 100 : 400);
  }
  async load(track) {
    const no = ++this.loadNo;
    this.playing = false; this.buffers = {};
    const st = await api("/api/player/load", { json: { track_id: track.id, context: state.tracks.filter(t => t.status === "done").map(t => t.id) } });
    if (no !== this.loadNo) return;  // あとから別の曲が選ばれた
    this.buffers = Object.fromEntries(st.stems.map(s => [s, true]));
    this.duration = st.duration; this.setPos(0);
    if (st.error) toast(st.error);
  }
  play() { if (!Object.keys(this.buffers).length) return; if (this.time >= this.duration - 0.05) this.setPos(0); this.setPos(this.time); this.playing = true; this.cmd({ action: "play" }); }
  stop(reset = false) {
    this.setPos(reset ? 0 : this.time); this.playing = false;
    if (reset) { this.loadNo++; this.buffers = {}; this.duration = 0; this.cmd({ action: "unload" }); }
    else this.cmd({ action: "pause" });
  }
  toggle() { this.playing ? this.stop() : this.play(); }
  seek(t) { this.setPos(Math.max(0, Math.min(t, this.duration))); this.cmd({ action: "seek", time: this.pos }); }
  setLevel(s, v) { this.levels[s] = v; this.cmd({ action: "stem", stem: s, level: v }); }
  setMuted(s, m) { this.muted[s] = m; this.cmd({ action: "stem", stem: s, muted: m }); }
  setMaster(v) { this.cmd({ action: "master", value: v }); }
  level(s) { return this.playing ? Math.min(1, (this.peaks[s] || 0) * 1.15) : 0; }
}

// ---------- 下部プレーヤー ----------
function onEngineChange() {
  $("#btnPlay").innerHTML = icon(engine.playing ? "pause" : "play");
  $("#btnPlay").setAttribute("aria-label", engine.playing ? "一時停止" : "再生");
  $("#btnPlay").classList.toggle("is-playing", engine.playing);
  syncNowRows();
}
// v1.3：ライブラリの行・ホームのカードで、いま再生中の曲を強調（DEVLOG #50）
function syncNowRows() {
  const id = state.track?.id;
  $$("[data-row]").forEach(r => {
    const now = r.dataset.row === id;
    r.classList.toggle("now", now);
    r.classList.toggle("is-playing", now && engine.playing);
    const b = $(".row-play", r);
    if (b) { b.innerHTML = icon(now && engine.playing ? "pause" : "play"); b.setAttribute("aria-label", now && engine.playing ? "一時停止" : "再生"); }
  });
  $$(".card[data-open]").forEach(c => { c.classList.toggle("playing", c.dataset.open === id); c.classList.toggle("is-playing", c.dataset.open === id && engine.playing); });
}
// その場で再生（画面は移らない）。再生中の曲なら一時停止
async function playInPlace(id) {
  if (state.track?.id === id && Object.keys(engine.buffers).length) { engine.toggle(); onEngineChange(); return; }
  const t = state.tracks.find(x => x.id === id) || await api(`/api/tracks/${id}`);
  if (t.status !== "done") return toast("この曲はまだ分離中です");
  state.track = t; pitchHist.length = 0; updateNowPlaying(); syncNowRows();
  $$(`[data-row="${id}"]`).forEach(r => r.classList.add("loading"));
  try { await engine.load(t); await loadLyrics(); engine.play(); }
  catch (e) { toast("音声を読み込めませんでした: " + e.message, true); }
  $$("[data-row]").forEach(r => r.classList.remove("loading"));
  onEngineChange();
}
function updateNowPlaying() {
  const t = state.track;
  $("#npTitle").translate = !t;  // 曲名は翻訳しない（v1.4）
  $("#npTitle").textContent = t ? t.title : "曲が選ばれていません";
  $("#npSub").textContent = t ? [t.artist, t.key ? `KEY ${t.key.label}` : "", t.key?.bpm ? `BPM ${Math.round(t.key.bpm)}` : ""].filter(Boolean).join(" ・ ") : "ライブラリから曲を選んでください";
  $("#npCover").style.cssText = t ? coverStyle(t.title) : "";
  $("#npCover").innerHTML = t ? coverArt(t) : "";
  $("[data-quick=lead]").hidden = !!t && !t.stems?.includes("lead");  // 伴奏だけ取り込んだ曲
  $("[data-quick=backing]").hidden = !t?.stems?.includes("backing");
  syncQuick();
}
function syncQuick() { $$("[data-quick]").forEach(b => b.setAttribute("aria-pressed", String(!engine.muted[b.dataset.quick]))); }
$("#btnPlay").onclick = () => { if (!state.track) return toast("先にライブラリから曲を選んでください"); engine.toggle(); onEngineChange(); };
// ---------- 不具合・要望を送る（v1.3・DEVLOG #54） ----------
function openReport() {
  const sys = state.system || {}, dev = sys.devices || {};
  const env = [
    `- Hamoru Beat: v${sys.version || "?"}`,
    `- OS: ${sys.platform || navigator.platform}`,
    `- Python: ${sys.python || "?"}`,
    `- 処理: ${dev.cuda ? `GPU（${dev.gpu_name || "NVIDIA"}）` : dev.directml ? "GPU（DirectML）" : "CPU"}`,
    `- 画面: ${window.pywebview ? "アプリ画面" : "ブラウザ"} / ${location.hash || "#/"}`,
  ].join("\n");
  let kind = "bug";
  const m = modal(`<h3>${icon("bug")} 不具合・要望を送る</h3>
    <p class="muted small">GitHub の Issue として送ります（GitHub のアカウントが必要です）。アカウントがない場合は「内容をコピー」して、作者に直接送ってください。</p>
    <div class="rp-form">
      <div class="seg rp-kind"><button type="button" data-kind="bug" aria-pressed="true">不具合</button><button type="button" data-kind="idea" aria-pressed="false">要望</button><button type="button" data-kind="other" aria-pressed="false">その他</button></div>
      <label>ひとことで（タイトル）<input id="rpTitle" placeholder="例：分離が 90% で止まる"></label>
      <label>くわしく<textarea id="rpBody" placeholder="何をしたら、どうなったか。どうなってほしかったか。"></textarea></label>
      <label class="ck"><input type="checkbox" id="rpEnv" checked> 使っている環境を添える（ユーザー名や曲名は含みません）</label>
      <pre class="rp-env" id="rpEnvText">${esc(env)}</pre>
    </div>
    <div class="modal-actions"><button class="btn" id="rpCancel">キャンセル</button><button class="btn" id="rpCopy">内容をコピー</button><button class="btn primary" id="rpSend">GitHub で送る</button></div>`);
  $$("[data-kind]", m).forEach(b => b.onclick = () => { kind = b.dataset.kind; $$("[data-kind]", m).forEach(x => x.setAttribute("aria-pressed", String(x === b))); $("#rpBody").placeholder = kind === "idea" ? "あったら便利なこと・困っている場面" : "何をしたら、どうなったか。どうなってほしかったか。"; });
  $("#rpEnv").onchange = e => $("#rpEnvText").hidden = !e.target.checked;
  const compose = () => {
    const label = { bug: "不具合", idea: "要望", other: "その他" }[kind];
    const title = `[${label}] ${$("#rpTitle").value.trim() || "（タイトルなし）"}`;
    const body = `${$("#rpBody").value.trim() || "（内容）"}${$("#rpEnv").checked ? `\n\n### 環境\n${env}` : ""}`;
    return { title, body, label };
  };
  $("#rpCancel").onclick = () => m.close();
  $("#rpCopy").onclick = async () => { const c = compose(); try { await navigator.clipboard.writeText(`${c.title}\n\n${c.body}`); toast("コピーしました"); } catch { toast("コピーできませんでした", true); } };
  $("#rpSend").onclick = () => {
    const c = compose();
    if (!$("#rpTitle").value.trim() && !$("#rpBody").value.trim()) return toast("内容を書いてください", true);
    const q = new URLSearchParams({ title: c.title, body: c.body, labels: kind === "bug" ? "bug" : kind === "idea" ? "enhancement" : "" });
    const a = document.createElement("a"); a.href = `https://github.com/kyouki0104/hamoru-beat/issues/new?${q}`; a.target = "_blank"; a.rel = "noopener"; a.click();
    m.close(); toast("ブラウザで GitHub を開きました。内容を確認して「Submit」を押すと送られます");
  };
}
$("#btnReport").onclick = openReport;

// v1.3：左下の曲名・ジャケットを押すと再生中の画面（ミキサー・歌詞）へ（DEVLOG #53）
const goNowPlaying = () => { if (state.track) location.hash = `#/player/${state.track.id}`; };
$("#np").onclick = goNowPlaying;
$("#np").onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); goNowPlaying(); } };
$("#btnBack").onclick = () => engine.seek(engine.time - 5);
$("#btnFwd").onclick = () => engine.seek(engine.time + 5);
$("#seek").oninput = e => engine.seek((e.target.value / 1000) * engine.duration);
$("#master").oninput = e => engine.setMaster(e.target.value / 100);
$$("[data-quick]").forEach(b => b.onclick = () => { const s = b.dataset.quick; engine.setMuted(s, !engine.muted[s]); syncQuick(); syncMixer(); });
$("#btnCollapse").onclick = () => $("#app").classList.toggle("collapsed");
$("#globalSearch").oninput = e => { state.query = e.target.value; if (!location.hash.startsWith("#/library")) location.hash = "#/library"; else { renderLibraryRows(); restoreLibPos(); } };
document.addEventListener("keydown", e => {
  if (e.code === "Space" && !["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(document.activeElement.tagName)) { e.preventDefault(); $("#btnPlay").click(); }
});

let lastSent = 0, lastLine = -2;
function tick() {
  // 途中でエラーが出ても、次の描画を必ず続ける（止まると歌詞のハイライトも止まる・DEVLOG #70）
  try { tickOnce(); } catch (e) { reportError("tick", e); }
  requestAnimationFrame(tick);
}
function tickOnce() {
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
  if (now - lastSent > 120) { lastSent = now; live.send({ type: "state", track_id: state.track?.id, t, playing: engine.playing, line: idx, offset: userOffset() }); }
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
  live.send({ type: "lyrics", track_id: state.track.id, title: state.track.title, artist: state.track.artist, lines: state.lyrics.lines, offset: state.lyrics.offset });
  lastLine = -2;
}

// ---------- ルーター ----------
const routes = { home: viewHome, player: viewPlayer, library: viewLibrary, separate: viewSeparate, import: viewImport, live: viewLive, roadmap: viewRoadmap, settings: viewSettings };
async function route() {
  const [name, arg] = (location.hash.replace(/^#\//, "") || "home").split("/");
  $$(".nav a").forEach(a => a.classList.toggle("on", a.dataset.route === name));
  stopPolling();
  await (routes[name] || viewHome)(arg);
  if (name !== "library") $("#view").scrollTop = 0;  // ライブラリでスクロールした分を、ほかの画面に持ち込まない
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
          <div class="drop" id="drop" tabindex="0" role="button" aria-label="音声ファイルを選ぶ">${icon("up")}<b>曲やフォルダをここにドラッグ</b><span class="muted small">何曲でもまとめて入れられます。追加するとすぐに分離が始まります</span>
            <span class="drop-btns"><button type="button" class="btn sm" id="pickFiles">${icon("note")}ファイルを選ぶ（複数可）</button><button type="button" class="btn sm" id="pickFolder">${icon("lib")}フォルダを選ぶ</button></span></div>
          <input type="file" id="file" accept="audio/*,.flac,.m4a,.ogg,.aac,.aiff,.aif,.wav,.mp3" multiple hidden>
          <input type="file" id="folder" webkitdirectory multiple hidden>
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
  drop.onclick = e => { if (!e.target.closest("button")) file.click(); };
  $("#pickFiles").onclick = () => file.click();
  $("#pickFolder").onclick = () => $("#folder").click();
  $("#folder").onchange = e => { upload([...e.target.files]); e.target.value = ""; };
  drop.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); file.click(); } };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = async e => { e.preventDefault(); drop.classList.remove("over"); upload(await droppedFiles(e.dataTransfer)); };
  file.onchange = () => { upload([...file.files]); file.value = ""; };
  renderJobs(); renderFlow(); refreshJobs();
  pollTimer = setInterval(async () => { await refreshJobs(); renderFlow(); }, 1500);
}

// v1.3：複数ファイル・フォルダごと（DEVLOG #63）。フォルダは中のサブフォルダまで探し、音声ファイルだけを使う
const AUDIO_EXT = [".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".aiff", ".aif"];
const isAudio = f => AUDIO_EXT.some(x => f.name.toLowerCase().endsWith(x));
async function droppedFiles(dt) {
  const entries = [...(dt.items || [])].map(i => i.webkitGetAsEntry?.()).filter(Boolean);
  if (!entries.length) return [...dt.files];
  const out = [];
  const walk = async entry => {
    if (entry.isFile) { const f = await new Promise((ok, ng) => entry.file(ok, ng)); f._path = entry.fullPath; out.push(f); return; }
    const reader = entry.createReader();
    for (;;) {
      const batch = await new Promise((ok, ng) => reader.readEntries(ok, ng));
      if (!batch.length) break;
      for (const e of batch) await walk(e);
    }
  };
  for (const e of entries) await walk(e);
  return out;
}
async function upload(files) {
  const audio = files.filter(isAudio), other = files.length - audio.length;
  if (!audio.length) { if (files.length) toast("音声ファイルが見つかりませんでした（MP3・WAV・FLAC・M4A など）", true); return; }
  if (audio.length > 30 && !confirm(`${audio.length} 曲を分離します。時間がかかりますが、よろしいですか？`)) return;
  if (other) toast(`音声ではないファイル ${other} 個は飛ばしました`);
  let created = 0;
  // 一度に送ると大きくなりすぎるので、5 曲ずつに分けて送る
  for (let i = 0; i < audio.length; i += 5) {
    const fd = new FormData();
    audio.slice(i, i + 5).forEach(f => fd.append("files", f, f.name));
    fd.append("mode", state.settings.mode); fd.append("quality", state.settings.quality); fd.append("device", state.settings.device);
    try {
      const r = await api("/api/separate", { method: "POST", body: fd });
      created += r.created.length;
      r.skipped.forEach(s => toast(`${s.file}：${s.reason}`, true));
      if (audio.length > 5) toast(`追加中… ${Math.min(i + 5, audio.length)} / ${audio.length} 曲`);
      await refreshTracks(); renderJobs(); renderFlow();
    } catch (e) { toast(e.message, true); break; }
  }
  if (created) toast(`${created}曲を分離の順番待ちに追加しました`);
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
  const sep = state.sep || {}, rank = t => t.id === sep.current ? 0 : t.status === "processing" ? 1 : t.status === "queued" ? 2 : t.status === "error" ? 3 : 4;
  // いまの曲 → 待っている曲（入れた順）→ 失敗 → 最近終わった曲（DEVLOG #90）
  const recent = state.tracks.filter(t => t.status !== "done" || Date.now() / 1000 - t.created_at < 3600)
    .sort((a, b) => rank(a) - rank(b) || (rank(a) === 2 ? a.created_at - b.created_at : b.created_at - a.created_at));
  const busy = recent.filter(t => rank(t) < 3).length;
  const html = (busy || sep.paused ? `<div class="job-bar"><span>${sep.paused ? "一時停止中" : "分離しています"}</span><span class="muted">${`残り ${busy} 曲`}</span>
      <button class="btn sm ${sep.paused ? "primary" : ""}" data-sep="${sep.paused ? "resume" : "pause"}">${icon(sep.paused ? "play" : "pause")}<span>${sep.paused ? "再開" : "一時停止"}</span></button></div>` : "")
    + recent.slice(0, 30).map(t => `
    <div class="job ${t.status === "error" ? "error" : ""}">
      <div><div class="job-title">${esc(t.title)}</div>
      <div class="job-step">${t.status === "error" ? esc(t.error || "エラー") : esc(t.step || "待機中")}${t.key ? ` ・ KEY ${esc(t.key.label)}${t.key.bpm ? ` ・ BPM ${Math.round(t.key.bpm)}` : ""}` : ""}${jobInfo(t)}</div></div>
      <div>${t.status === "done" ? `<button class="btn sm primary" data-open="${t.id}">${icon("play")}再生する</button>` : `<span class="tag ${t.status === "error" ? "amber" : "ice"}">${t.status === "error" ? "失敗" : `${t.progress || 0}%`}</span> ${t.status === "error" ? `<button class="btn sm" data-retry="${t.id}">もう一度分離</button> ` : ""}<button class="btn sm ghost" data-deljob="${t.id}">削除</button>`}</div>
      <div class="bar"><i style="width:${t.status === "done" ? 100 : t.progress || 0}%"></i></div>
    </div>`).join("");
  if (box._html === html) return;  // 変わっていないのに作り直すと、押している途中のボタンが消える
  box._html = html; box.innerHTML = html;
  bindOpen(box);
  const reload = async () => { await refreshJobs(); renderFlow(); };
  $$("[data-sep]", box).forEach(b => b.onclick = async () => { b.disabled = true; try { await api(`/api/separation/${b.dataset.sep}`, { method: "POST" }); } catch (e) { toast(e.message, true); b.disabled = false; } await reload(); });
  $$("[data-retry]", box).forEach(b => b.onclick = async () => { b.disabled = true; try { await api(`/api/tracks/${b.dataset.retry}/retry`, { method: "POST" }); } catch (e) { toast(e.message, true); b.disabled = false; } await reload(); });
  $$("[data-deljob]", box).forEach(b => b.onclick = () => {
    const t = state.tracks.find(x => x.id === b.dataset.deljob); if (!t) return;
    const m = modal(`<h3>「${esc(t.title)}」を削除しますか？</h3><p class="muted">分離をやめて、この曲をライブラリから消します。元の音楽ファイルは消えません。</p><div class="modal-actions"><button class="btn" id="mNo">やめる</button><button class="btn primary" id="mYes">削除する</button></div>`);
    $("#mNo").onclick = () => m.close();
    $("#mYes").onclick = async () => { try { await api(`/api/tracks/${t.id}`, { method: "DELETE" }); toast("削除しました"); } catch (e) { toast(e.message, true); } m.close(); await reload(); };
  });
}
async function refreshJobs() {
  const [sep] = await Promise.all([api("/api/separation").catch(() => null), refreshTracks()]);
  state.sep = sep; renderJobs();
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
        <div class="cover pl-cover" style="${coverStyle(t.title)}">${coverArt(t, true)}
          <div class="cv-actions">
            <button class="cv-btn" id="cvFind">${icon("search")}ネットで探す</button>
            <button class="cv-btn" id="cvPick">${icon("image")}画像を選ぶ</button>
            ${t.has_cover && t.cover_source !== "embedded" ? `<button class="cv-btn" id="cvReset">${icon("undo")}元に戻す</button>` : ""}
          </div>
          <input type="file" id="cvFile" accept="image/png,image/jpeg,image/webp" hidden>
        </div>
        ${t.cover_source === "itunes" && t.cover_store_url ? `<a class="store-badge" href="${esc(t.cover_store_url)}" target="_blank" rel="noopener" title="このジャケットは Apple の iTunes から取得しました">${icon("ext")}Apple Music でこの曲を見る</a>` : t.cover_source === "caa" ? `<span class="store-badge plain">ジャケット：Cover Art Archive</span>` : ""}
        <h1 class="pl-title">${esc(t.title)}</h1>
        <div class="pl-sub"><b>${esc(t.artist || "アーティスト未設定")}</b> ・ ${MODE_LABEL[t.options?.mode] || ""} <button class="linkbtn" id="btnInfo" title="曲名とアーティスト名を直す">${icon("edit")}直す</button></div>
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
            <button class="btn sm" id="btnMatch">${icon("search")}探す</button>
            <button class="btn sm" id="btnTiming">${icon("sliders")}時間を直す</button>
            <button class="btn sm" id="btnFuri" aria-pressed="${furiOn()}" title="日本語の歌詞に読みがなを付ける">${icon("note")}ふりがな</button>
            <button class="btn sm" id="btnFuriEdit" ${furiOn() ? "" : "hidden"} title="特別な読み（運命→さだめ など）を直す">${icon("edit")}読みを直す</button>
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
        <button class="pitch-toggle" id="pitchToggle" aria-expanded="${pitchOpen()}">${icon("harm")}<span>音程ガイド</span><small>旋律の表示と採点は v1.7 で追加予定</small>${icon("chev")}</button>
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
  $("#btnMatch").onclick = openMatch;
  $("#btnTiming").onclick = openTimingEditor;
  $("#btnFuri").onclick = () => {
    const on = !furiOn();
    try { localStorage.setItem("hamoru.furigana", on ? "1" : "0"); } catch {}
    $("#btnFuri").setAttribute("aria-pressed", on); $("#btnFuriEdit").hidden = !on;
    renderLyrics();
  };
  $("#btnFuriEdit").onclick = openReadingEditor;
  const panel = $(".ly-panel");
  panel.ondragover = e => { if ([...(e.dataTransfer?.items || [])].some(i => i.kind === "file")) { e.preventDefault(); panel.classList.add("dropping"); } };
  panel.ondragleave = () => panel.classList.remove("dropping");
  panel.ondrop = e => { e.preventDefault(); panel.classList.remove("dropping"); importLyricsFile(e.dataTransfer.files?.[0]); };
  $("#btnInfo").onclick = () => {
    const m = modal(`<h3>曲名とアーティスト名</h3><p class="muted small">ファイルに情報がない曲は、ここで直すと歌詞やジャケットが探しやすくなります。</p>
      <div class="info-form"><label>曲名<input id="inTitle" value="${esc(t.title)}"></label><label>アーティスト<input id="inArtist" value="${esc(t.artist || "")}" placeholder="例：424"></label></div>
      <div class="modal-actions"><button class="btn" id="mCancel">キャンセル</button><button class="btn primary" id="mSave">保存する</button></div>`);
    $("#mCancel").onclick = () => m.close();
    $("#mSave").onclick = async () => {
      const title = $("#inTitle").value.trim(); if (!title) return toast("曲名を入力してください", true);
      await persist({ title, artist: $("#inArtist").value.trim() }); m.close(); await refreshTracks(); viewPlayer(t.id); toast("保存しました");
    };
  };
  $("#cvFind").onclick = openMatch;
  $("#cvPick").onclick = () => $("#cvFile").click();
  $("#cvFile").onchange = async e => {
    const f = e.target.files?.[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    try { await api(`/api/tracks/${t.id}/cover`, { method: "POST", body: fd }); toast("ジャケットを変更しました"); await refreshTracks(); viewPlayer(t.id); }
    catch (err) { toast(err.message, true); }
  };
  $("#cvReset")?.addEventListener("click", async () => {
    try { await api(`/api/tracks/${t.id}/cover`, { method: "DELETE" }); toast("ジャケットを元に戻しました"); await refreshTracks(); viewPlayer(t.id); }
    catch (err) { toast(err.message, true); }
  });
  // v1.3：分離後に自動で付けたときは、一度だけ知らせる
  if (t.match?.status === "applied" && !t.match_seen) {
    const a = t.match.applied || {};
    const what = [a.lyrics === "synced" ? "時間付きの歌詞" : a.lyrics === "plain" ? "歌詞（時間なし）" : "", a.cover ? "ジャケット" : ""].filter(Boolean).join("と");
    if (what) toast(`${what}を自動で付けました（${esc(t.match.picked?.source || "")}）。違うときは「探す」から選び直せます`);
    persist({ match_seen: true });
  }
  $("#btnTranslate").onclick = translateLyrics;
  $("#btnAnalyze")?.addEventListener("click", async () => { toast("キーを解析しています…"); try { await api(`/api/tracks/${t.id}/analyze`, { method: "POST" }); viewPlayer(t.id); } catch (e) { toast(e.message, true); } });
}
const fmtOff = v => `${v >= 0 ? "+" : ""}${v.toFixed(1)}s`;
function syncMixer() { $$("[data-mute]").forEach(b => { const s = b.dataset.mute; b.setAttribute("aria-pressed", String(!engine.muted[s])); $(`#ch-${s}`)?.classList.toggle("off", !!engine.muted[s]); }); }

function renderLyrics() {
  const box = $("#lyrics"); if (!box) return;
  const L = state.lyrics;
  const al = state.track?.align;
  if (al?.status === "running") {
    box.innerHTML = `<div class="ly-empty"><div><p>${icon("spark")} AI で歌詞の時間を合わせています</p><div class="al-bar"><i style="width:${al.progress || 1}%"></i></div><p class="muted small">${esc(al.step || "")}（${al.progress || 0}%）。分離したボーカルを聞いて、各行がいつ歌われるかを探しています。</p></div></div>`;
    pollAlign(); return;
  }
  if (!L?.has_lyrics) {
    const m = state.track?.match;
    const hint = al?.status === "error" ? `AI の時間合わせに失敗しました：${esc(al.error || "")}`
      : state.track?.has_plain_lyrics ? "時間のない歌詞が保存されています。AI で時間を合わせられます。"
      : m?.status === "need_artist" ? "アーティスト名がわからないため、自動では探しませんでした。「直す」で入れてから探してください。"
      : m?.status === "candidates" ? `ネットに候補が ${m.count} 件あります。選ぶと歌詞とジャケットを付けられます。`
      : m?.status === "error" ? "分離のあと歌詞を探せませんでした（インターネットの接続を確認してください）。" : "";
    box.innerHTML = `<div class="ly-empty"><div><p>この曲にはまだ歌詞がありません。</p>${hint ? `<p class="muted small">${hint}</p>` : ""}
      <div class="ly-empty-btns">${state.track?.has_plain_lyrics ? `<button class="btn primary" id="alignLy">${icon("spark")}AI で時間を合わせる</button>` : ""}<button class="btn ${state.track?.has_plain_lyrics ? "" : "primary"}" id="findLy">${icon("search")}ネットで探す</button><button class="btn" id="webLy">${icon("ext")}ブラウザで探す</button><button class="btn" id="addLy">${icon("edit")}自分で貼る</button></div>
      <p class="muted small ly-drop-hint">LRC・テキストのファイルをここにドラッグしても読み込めます</p></div></div>`;
    $("#addLy").onclick = () => editLyrics(); $("#findLy").onclick = openMatch; $("#webLy").onclick = () => searchLyricsInBrowser();
    $("#alignLy")?.addEventListener("click", () => startAlign(null)); return;
  }
  const fr = furiOn() ? furiFor(L) : null;
  box.classList.toggle("furi", !!fr);
  box.innerHTML = L.lines.map((l, i) => `<div class="ly" data-i="${i}" data-t="${l.time}"><span class="ts">[${mmss(l.time)}]</span><div class="tx"><div class="o"><span>${fr?.[i] ? rubyHtml(fr[i]) : esc(l.text) || "♪"}</span></div>${l.translation && l.translation !== l.text ? `<div class="t">${esc(l.translation)}</div>` : ""}</div></div>`).join("");
  $$(".ly", box).forEach(el => el.onclick = () => engine.seek(Number(el.dataset.t) - (L.offset || 0) - userOffset() + 0.01));
  lastLine = -2;
}
// ---------- ふりがな（v1.4・DEVLOG #68）：漢字に読みを付ける。読みは曲ごとに直せる ----------
const HAS_KANJI = /[\u3400-\u9fff\uf900-\ufaff々]/;
const furiOn = () => { try { return localStorage.getItem("hamoru.furigana") === "1"; } catch { return false; } };
const furiCache = { key: "", lines: null, loading: "" };
const rubyHtml = segs => segs.map(([s, r]) => r ? `<ruby>${esc(s)}<rt>${esc(r)}</rt></ruby>` : esc(s)).join("");
const furiKey = L => `${state.track?.id}|${L.lines.map(l => l.text).join("\n")}`;
function furiFor(L) {
  if (!L.lines.some(l => HAS_KANJI.test(l.text))) return null;
  const key = furiKey(L);
  if (furiCache.key === key) return furiCache.lines;
  if (furiCache.loading !== key) {
    furiCache.loading = key;
    api(`/api/tracks/${state.track.id}/furigana`, { json: { lines: L.lines.map(l => l.text) } })
      .then(r => { furiCache.key = key; furiCache.lines = r.lines; if (state.lyrics === L) renderLyrics(); })
      .catch(e => { toast(e.message, true); try { localStorage.setItem("hamoru.furigana", "0"); } catch {} $("#btnFuri")?.setAttribute("aria-pressed", "false"); const b = $("#btnFuriEdit"); if (b) b.hidden = true; })
      .finally(() => { if (furiCache.loading === key) furiCache.loading = ""; });
  }
  return null;
}
async function openReadingEditor() {
  const t = state.track, L = state.lyrics;
  if (!L?.has_lyrics || !L.lines.length) return toast("先に歌詞を追加してください");
  let res;
  try { res = await api(`/api/tracks/${t.id}/furigana`, { json: { lines: L.lines.map(l => l.text), words: true } }); } catch (e) { return toast(e.message, true); }
  const words = res.words || [];
  if (!words.length) return toast("この歌詞には漢字がありません");
  const m = modal(`<h3>${icon("edit")} 読みを直す</h3>
    <p class="muted small">歌では「運命」を「さだめ」と読むように、ふつうと違う読みをすることがあります。直したい単語の右に読みを入れてください（空欄は自動の読み）。この曲だけに使われます。</p>
    <div class="rd-list" id="rdList">${words.map((w, i) => `<div class="rd-row"><b translate="no">${esc(w.word)}</b><span class="muted small" translate="no">${esc(w.auto || "—")}</span><input data-w="${i}" value="${esc(w.reading)}" placeholder="${esc(w.auto)}" aria-label="${esc(w.word)} の読み" translate="no"></div>`).join("")}</div>
    <div class="rd-add"><input id="rdNewW" placeholder="単語（例：本気）" maxlength="40"><input id="rdNewR" placeholder="読み（例：マジ）" maxlength="60"><button class="btn sm" id="rdAdd">${icon("plus")}追加</button></div>
    <div class="modal-actions"><span class="sp"></span><button class="btn" id="rdCancel">キャンセル</button><button class="btn primary" id="rdSave">保存する</button></div>`, "rd");
  const extra = {};
  $("#rdAdd", m).onclick = () => {
    const w = $("#rdNewW", m).value.trim(), r = $("#rdNewR", m).value.trim();
    if (!w || !r || !HAS_KANJI.test(w)) return toast("漢字を含む単語と読みを入れてください", true);
    extra[w] = r; $("#rdNewW", m).value = ""; $("#rdNewR", m).value = "";
    $("#rdList", m).insertAdjacentHTML("afterbegin", `<div class="rd-row"><b translate="no">${esc(w)}</b><span class="muted small">—</span><input value="${esc(r)}" disabled translate="no"></div>`);
  };
  $("#rdCancel", m).onclick = () => m.close();
  $("#rdSave", m).onclick = async () => {
    const ov = { ...extra };
    $$("[data-w]", m).forEach(inp => { const v = inp.value.trim(); if (v) ov[words[Number(inp.dataset.w)].word] = v; });
    try { await api(`/api/tracks/${t.id}/furigana`, { method: "PUT", json: { overrides: ov } }); } catch (e) { return toast(e.message, true); }
    furiCache.key = ""; m.close(); renderLyrics(); toast("読みを保存しました");
  };
}
// ---------- 時間を直す（v1.3・DEVLOG #58）：再生しながらタップで合わせる・行ごとに微調整 ----------
const fmtT = t => { t = Math.max(0, t); const m = Math.floor(t / 60); return `${String(m).padStart(2, "0")}:${(t - m * 60).toFixed(2).padStart(5, "0")}`; };
const parseT = v => { const m = String(v).trim().match(/^(\d{1,3}):(\d{1,2}(?:\.\d{1,3})?)$/); return m ? Number(m[1]) * 60 + Number(m[2]) : null; };
function openTimingEditor() {
  const t = state.track, L = state.lyrics;
  if (!L?.has_lyrics || !L.lines.length) return toast("先に歌詞を追加してください");
  if (!Object.keys(engine.buffers).length) return toast("音声を読み込んでから開いてください");
  const base = (L.offset || 0) + userOffset();
  const rows = L.lines.map(l => ({ time: Math.max(0, l.time - base), text: l.text, tr: L.translated ? "" : (l.translation || "") }));
  let cur = 0, tapping = false, raf = 0;
  const m = modal(`<h3>${icon("sliders")} 時間を直す</h3>
    <p class="muted small">「タップで合わせる」を押すと選んだ行の少し前から再生します。<b>その行を歌い始めた瞬間にスペースキー</b>（または「この行！」）を押すと、時間が入って次の行へ進みます。1 行だけ直すときは ±0.1 秒のボタンや「今」を使ってください。</p>
    <div class="te-bar">
      <button class="btn primary" id="teTap">${icon("play")}タップで合わせる</button>
      <button class="btn" id="teHit" disabled>この行！<kbd>Space</kbd></button>
      <span class="te-now" id="teNow">00:00.00</span>
      <button class="btn ghost" id="tePause">${icon("pause")}止める</button>
    </div>
    <div class="te-list" id="teList"></div>
    <div class="modal-actions"><span class="muted small" id="teInfo"></span><span class="sp"></span><button class="btn" id="teCancel">キャンセル</button><button class="btn primary" id="teSave">保存する</button></div>`, "wide te");
  const list = $("#teList", m);
  const render = () => {
    list.innerHTML = rows.map((r, i) => {
      const bad = i > 0 && r.time < rows[i - 1].time - 0.001;
      return `<div class="te-row${i === cur ? " cur" : ""}${bad ? " bad" : ""}" data-i="${i}">
        <button class="te-go" data-go="${i}" title="この行の少し前から再生">${icon("play")}</button>
        <input class="te-time" data-t="${i}" value="${fmtT(r.time)}" aria-label="${i + 1} 行目の開始時間">
        <button class="te-n" data-n="${i}:-0.1">−0.1</button><button class="te-n" data-n="${i}:0.1">+0.1</button>
        <button class="te-n" data-set="${i}" title="いま再生している位置にする">今</button>
        <span class="te-tx">${esc(r.text) || "♪"}${r.tr ? `<small>${esc(r.tr)}</small>` : ""}</span></div>`;
    }).join("");
    $$("[data-go]", list).forEach(b => b.onclick = () => { cur = Number(b.dataset.go); engine.seek(Math.max(0, rows[cur].time - 1)); if (!engine.playing) { engine.play(); onEngineChange(); } render(); });
    $$("[data-n]", list).forEach(b => b.onclick = () => { const [i, d] = b.dataset.n.split(":").map(Number); rows[i].time = Math.max(0, Math.round((rows[i].time + d) * 100) / 100); cur = i; render(); });
    $$("[data-set]", list).forEach(b => b.onclick = () => { const i = Number(b.dataset.set); rows[i].time = Math.round(engine.time * 100) / 100; cur = i; render(); });
    $$("[data-t]", list).forEach(inp => inp.onchange = () => { const i = Number(inp.dataset.t), v = parseT(inp.value); if (v == null) { toast("「分:秒」の形で入力してください（例 01:23.45）", true); inp.value = fmtT(rows[i].time); return; } rows[i].time = v; render(); });
    $$(".te-row", list).forEach(r => r.addEventListener("click", e => { if (e.target.closest("button,input")) return; cur = Number(r.dataset.i); render(); }));
    $("#teInfo", m).textContent = `${cur + 1} / ${rows.length} 行目を選択中`;
    list.querySelector(".te-row.cur")?.scrollIntoView({ block: "nearest" });
  };
  const hit = () => { if (!tapping) return; rows[cur].time = Math.round(engine.time * 100) / 100; if (cur < rows.length - 1) cur++; else { tapping = false; $("#teHit", m).disabled = true; toast("最後の行まで合わせました"); } render(); };
  $("#teTap", m).onclick = () => { tapping = true; $("#teHit", m).disabled = false; engine.seek(Math.max(0, rows[cur].time - 3)); if (!engine.playing) { engine.play(); onEngineChange(); } };
  $("#teHit", m).onclick = hit;
  $("#tePause", m).onclick = () => { if (engine.playing) { engine.toggle(); onEngineChange(); } tapping = false; $("#teHit", m).disabled = true; };
  m.addEventListener("keydown", e => {
    if (e.code !== "Space" || e.target.tagName === "INPUT") return;
    e.preventDefault(); e.stopPropagation();
    if (tapping) hit(); else { engine.toggle(); onEngineChange(); }
  }, true);
  const loop = () => {
    if (!m.open) return;
    $("#teNow", m).textContent = fmtT(engine.time);
    let playing = -1; rows.forEach((r, i) => { if (r.time <= engine.time + 0.02) playing = i; });
    $$(".te-row", list).forEach((el, i) => el.classList.toggle("playing", i === playing));
    raf = requestAnimationFrame(loop);
  };
  raf = requestAnimationFrame(loop);
  m.addEventListener("close", () => cancelAnimationFrame(raf), { once: true });
  $("#teCancel", m).onclick = () => m.close();
  $("#teSave", m).onclick = async () => {
    const lrcText = rows.map(r => `[${fmtT(r.time)}]${r.text}` + (r.tr ? `\n[${fmtT(r.time)}]${r.tr}` : "")).join("\n");
    try {
      await api(`/api/tracks/${t.id}/lyrics`, { method: "PUT", json: { lrc: lrcText } });
      t.lyric_offset = 0; await api(`/api/tracks/${t.id}`, { method: "PATCH", json: { lyric_offset: 0 } }).catch(() => {});
      m.close(); await loadLyrics(); renderLyrics(); viewPlayer(t.id); toast("歌詞の時間を保存しました");
    } catch (e) { toast(e.message, true); }
  };
  render();
}

// ---------- AI で歌詞の時間を合わせる（v1.3・DEVLOG #57） ----------
let alignTimer = null;
function pollAlign() {
  if (alignTimer) return;
  const id = state.track?.id;
  alignTimer = setInterval(async () => {
    if (state.track?.id !== id) { clearInterval(alignTimer); alignTimer = null; return; }
    try {
      const t = await api(`/api/tracks/${id}`); state.track.align = t.align; state.track.has_lyrics = t.has_lyrics;
      if (t.align?.status !== "running") {
        clearInterval(alignTimer); alignTimer = null;
        if (t.align?.status === "done") toast(`時間を合わせました（${t.align.lines} 行・${t.align.seconds} 秒）。ずれている行は「時間を直す」で直せます`);
        else toast(t.align?.error || "時間を合わせられませんでした", true);
        await loadLyrics();
      }
      renderLyrics();
    } catch {}
  }, 1500);
}
async function startAlign(text) {
  const t = state.track; if (!t) return;
  try { const al = await api(`/api/tracks/${t.id}/align`, { json: { text } }); t.align = al; renderLyrics(); toast("AI で歌詞の時間を合わせています（1〜2 分ほど）"); }
  catch (e) { toast(e.message, true); }
}
// v1.3：ネットの歌詞データベースにない曲は、ブラウザで歌詞を探して貼ってもらう（DEVLOG #61）
function searchLyricsInBrowser(title, artist) {
  const t = state.track;
  const q = `${title ?? match_clean(t?.title || "")} ${artist ?? (t?.artist || "")} 歌詞`.replace(/\s+/g, " ").trim();
  const a = document.createElement("a"); a.href = `https://www.google.com/search?q=${encodeURIComponent(q)}`; a.target = "_blank"; a.rel = "noopener"; a.click();
  editLyrics("", true);
}
const match_clean = title => title.replace(/[_\s-]*(full|demo|inst|off ?vocal|karaoke)\d*$/i, "").trim() || title;
const hasTimestamps = text => /\[\d{1,3}:\d{1,2}([.:]\d{1,3})?\]/.test(text);
async function importLyricsFile(file) {
  if (!file) return;
  if (file.size > 512 * 1024) return toast("ファイルが大きすぎます", true);
  const text = await file.text();
  if (hasTimestamps(text)) {
    try { await api(`/api/tracks/${state.track.id}/lyrics`, { method: "PUT", json: { lrc: text } }); await loadLyrics(); renderLyrics(); toast(`「${file.name}」を読み込みました`); }
    catch (e) { toast(e.message, true); }
  } else editLyrics(text);
}

function modal(html, cls = "") { const m = $("#modal"); m.className = "modal" + (cls ? " " + cls : ""); m.innerHTML = html; m.showModal(); return m; }

// ---------- 歌詞とジャケットを探す（v1.3・DEVLOG #48） ----------
function openMatch() {
  const t = state.track; if (!t) return;
  const m = modal(`<div class="mt-head"><h3>${icon("search")}歌詞とジャケットを探す</h3>
      <p class="muted small">曲名とアーティスト名で、公開されている歌詞データベース（LRCLIB）と、ジャケット（iTunes、見つからなければ Cover Art Archive）を探します。送るのは曲名・アーティスト名だけで、音声は送りません。</p></div>
    <form class="mt-q" id="mtForm"><input id="mtTitle" placeholder="曲名" autocomplete="off"><input id="mtArtist" placeholder="アーティスト（わかれば）" autocomplete="off"><button class="btn primary" type="submit">${icon("search")}探す</button></form>
    <div class="mt-list" id="mtList"></div>
    <div class="mt-foot"><label class="ck"><input type="checkbox" id="mtUseLy" checked> 歌詞</label><label class="ck"><input type="checkbox" id="mtUseCv" checked> ジャケット</label>
      <span class="muted small" id="mtStatus">候補を選んでください</span><span class="sp"></span>
      <button class="btn" id="mtCancel" type="button">キャンセル</button><button class="btn primary" id="mtApply" type="button" disabled>この曲に使う</button></div>`, "wide");
  let cands = [], sel = -1;
  const list = $("#mtList", m);
  let showOthers = false;
  const render = () => {
    if (!cands.length) { list.innerHTML = `<div class="mt-empty">見つかりませんでした。曲名やアーティスト名を変えて探すか、ブラウザで歌詞を探して貼ると AI で時間を合わせられます。<br><button type="button" class="btn sm" id="mtWeb" style="margin-top:12px">${icon("ext")}ブラウザで歌詞を探して貼る</button></div>`; $("#mtWeb", list).onclick = () => { const ti = $("#mtTitle", m).value.trim(), ar = $("#mtArtist", m).value.trim(); m.close(); searchLyricsInBrowser(ti, ar); }; return; }
    const exactN = cands.filter(c => c.exact).length;
    const exactLyrics = cands.some(c => c.exact && c.id.startsWith("lrclib:"));
    const card = (c, i) => {
      const near = c.duration_diff != null && c.duration_diff <= 3;
      return `<div class="mt-card${i === sel ? " on" : ""}" data-i="${i}" role="button" tabindex="0">
        <span class="mt-thumb">${c.cover_url ? `<img src="${esc(c.cover_url.replace("600x600", "200x200"))}" alt="" loading="lazy">` : icon("note")}</span>
        <span class="mt-info"><b>${esc(c.title)}</b><em>${esc(c.artist)}</em>
          <small>${esc(c.source)}${c.duration ? ` ・ ${mmss(c.duration)}` : ""}${c.album ? ` ・ ${esc(c.album)}` : ""}</small>
          <span class="mt-chips">${c.exact ? `<i class="ok">完全一致</i>` : ""}${near ? `<i class="ok">長さが一致</i>` : c.duration_diff != null ? `<i>長さ ${c.duration_diff > 0 ? "±" : ""}${Math.round(c.duration_diff)}秒</i>` : ""}${c.id.startsWith("lrclib:") ? (c.synced ? `<i>時間付き</i>` : `<i>時間なし</i>`) : `<i>ジャケットのみ</i>`}${c.cover_url ? "" : `<i>ジャケットなし</i>`}${(c.reasons || []).includes("別のアーティスト") ? `<i class="warn">別のアーティスト</i>` : ""}</span>
          ${c.preview ? `<span class="mt-pre">${esc(c.preview)}</span>` : ""}
          ${c.cover_source === "itunes" && c.store_url ? `<a class="store-link" href="${esc(c.store_url)}" target="_blank" rel="noopener">${icon("ext")}ジャケット：Apple Music で見る</a>` : c.cover_source === "caa" ? `<span class="store-link plain">ジャケット：Cover Art Archive</span>` : ""}</span></div>`;
    };
    const exactHtml = cands.map((c, i) => c.exact ? card(c, i) : "").join("");
    const others = cands.map((c, i) => !c.exact ? card(c, i) : "").join("");
    const webBtn = `<button type="button" class="btn sm" id="mtWeb">${icon("ext")}ブラウザで歌詞を探して貼る</button>`;
    list.innerHTML = (exactN ? `<div class="mt-sec">曲名とアーティスト名が一致（${exactN} 件）</div>${exactHtml}${exactLyrics ? "" : `<div class="mt-empty small">一致する歌詞はありませんでした。 ${webBtn}</div>`}`
        : `<div class="mt-empty small">曲名とアーティスト名が完全に一致する歌詞はありませんでした。${$("#mtArtist", m).value.trim() ? "" : "アーティスト名を入れると探しやすくなります。"}<br><button type="button" class="btn sm" id="mtWeb" style="margin-top:12px">${icon("ext")}ブラウザで歌詞を探して貼る</button></div>`)
      + (others ? `<button type="button" class="mt-more" id="mtMore">${showOthers ? "▲" : "▼"} 名前が一致しない候補（${cands.length - exactN} 件）</button>${showOthers ? others : ""}` : "");
    $("#mtMore", list)?.addEventListener("click", () => { showOthers = !showOthers; render(); });
    $("#mtWeb", list)?.addEventListener("click", () => { const ti = $("#mtTitle", m).value.trim(), ar = $("#mtArtist", m).value.trim(); m.close(); searchLyricsInBrowser(ti, ar); });
    $$(".mt-card", list).forEach(b => {
      b.onclick = e => { if (e.target.closest("a")) return; sel = Number(b.dataset.i); render(); syncFoot(); };
      b.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); b.click(); } };
    });
  };
  const syncFoot = () => {
    const c = cands[sel];
    const ly = $("#mtUseLy", m), cv = $("#mtUseCv", m);
    ly.disabled = !c || !c.id.startsWith("lrclib:"); cv.disabled = !c || !c.cover_url;
    if (ly.disabled) ly.checked = false; else if (!ly.dataset.touched) ly.checked = true;
    if (cv.disabled) cv.checked = false; else if (!cv.dataset.touched) cv.checked = true;
    $("#mtApply", m).disabled = !c || (!ly.checked && !cv.checked);
    const willAlign = c && ly.checked && !(c.synced && c.duration_diff != null && c.duration_diff <= 3);
    $("#mtApply", m).textContent = willAlign ? "AI で時間を合わせて使う" : "この曲に使う";
    $("#mtApply", m).title = willAlign ? "この歌詞の文字を使い、分離したボーカルを聞いて時間を合わせます" : "";
    $("#mtStatus", m).textContent = c ? `「${c.title}」${c.artist ? ` / ${c.artist}` : ""} を選択中` : "候補を選んでください";
  };
  ["#mtUseLy", "#mtUseCv"].forEach(id => $(id, m).onchange = e => { e.target.dataset.touched = "1"; syncFoot(); });
  const search = async (title, artist) => {
    list.innerHTML = `<div class="mt-empty">探しています…</div>`; sel = -1; syncFoot();
    try {
      const q = new URLSearchParams(); if (title != null) q.set("title", title); if (artist != null) q.set("artist", artist);
      const r = await api(`/api/tracks/${t.id}/match?${q}`);
      $("#mtTitle", m).value = r.title; $("#mtArtist", m).value = r.artist;
      cands = r.candidates; if (cands.length && cands[0].exact) sel = 0;
      render(); syncFoot();
    } catch (e) { list.innerHTML = `<div class="mt-empty err">${esc(e.message)}</div>`; }
  };
  $("#mtForm", m).onsubmit = e => { e.preventDefault(); search($("#mtTitle", m).value.trim(), $("#mtArtist", m).value.trim()); };
  $("#mtCancel", m).onclick = () => m.close();
  $("#mtApply", m).onclick = async () => {
    const c = cands[sel]; if (!c) return;
    const btn = $("#mtApply", m); btn.disabled = true; btn.textContent = "取り込み中…";
    try {
      const r = await api(`/api/tracks/${t.id}/match/apply`, { json: { id: c.id, cover_url: c.cover_url, use_lyrics: $("#mtUseLy", m).checked, use_cover: $("#mtUseCv", m).checked, artist: c.artist, mode: "auto", duration: c.duration, store_url: c.store_url || "", cover_source: c.cover_source || "" } });
      m.close();
      const a = r.applied;
      toast(a.lyrics === "aligning" ? "AI で歌詞の時間を合わせています（1〜2 分ほど）"
        : a.lyrics === "plain" ? "時間のない歌詞を保存しました。AI の部品を入れると時間を合わせられます"
        : [a.lyrics ? "歌詞" : "", a.cover ? "ジャケット" : "", a.artist ? "アーティスト名" : ""].filter(Boolean).join("・") + "を付けました");
      await refreshTracks(); viewPlayer(t.id);
    } catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = "この曲に使う"; }
  };
  search();
}
function editLyrics(prefill, fromBrowser = false) {
  const t = state.track;
  const m = modal(`<h3>歌詞を編集</h3>${fromBrowser ? `<p class="hint-box">${icon("ext")} ブラウザで検索結果を開きました。歌詞のページで歌詞を選んでコピーし、下に貼り付けてから「AI で時間を合わせる」を押してください。</p>` : ""}<p class="muted small">LRC 形式（[00:12.34]歌詞）で貼り付けてください。<b>時間のない歌詞</b>（1 行ずつ）を貼ったときは、「AI で時間を合わせる」で分離したボーカルに合わせて LRC を作れます。</p>
    <textarea id="lrcText" placeholder="[00:12.50]一行目の歌詞&#10;[00:15.20]二行目の歌詞&#10;&#10;または時間なしで&#10;一行目の歌詞&#10;二行目の歌詞"></textarea>
    <div class="modal-actions"><label class="btn ghost file-btn">${icon("up")}ファイルを開く<input type="file" id="lrcFile" accept=".lrc,.txt,text/plain" hidden></label>${fromBrowser ? "" : `<button class="btn ghost" id="mWeb">${icon("ext")}ブラウザで歌詞を探す</button>`}<span class="sp"></span><button class="btn" id="mCancel">キャンセル</button><button class="btn" id="mAlign">${icon("spark")}AI で時間を合わせる</button><button class="btn primary" id="mSave">保存する</button></div>`);
  const syncBtns = () => { const v = $("#lrcText").value; const timed = hasTimestamps(v); $("#mSave").disabled = !timed; $("#mAlign").disabled = !v.trim(); $("#mSave").title = timed ? "" : "時間のない歌詞は「AI で時間を合わせる」を使ってください"; };
  $("#lrcText").oninput = syncBtns;
  $("#lrcFile").onchange = async e => { const f = e.target.files?.[0]; if (f) { $("#lrcText").value = await f.text(); syncBtns(); } };
  $("#mWeb")?.addEventListener("click", () => { m.close(); searchLyricsInBrowser(); });
  $("#mAlign").onclick = () => { const v = $("#lrcText").value; m.close(); startAlign(v); };
  if (typeof prefill === "string") { $("#lrcText").value = prefill; setTimeout(syncBtns); }
  else if (state.lyrics?.has_lyrics) $("#lrcText").value = state.lyrics.lines.map(l => `[${String(Math.floor(l.time / 60)).padStart(2, "0")}:${(l.time % 60).toFixed(2).padStart(5, "0")}]${l.text}`).join("\n");
  syncBtns();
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

// ---------- 分離済みの曲の取り込み（DEVLOG #91） ----------
const IMP_SLOTS = [
  ["inst", "伴奏", "必須", "note"], ["lead", "メインボーカル", "なくてもよい", "mic"], ["backing", "ハモリ", "なくてもよい", "harm"],
  ["lyrics", "歌詞（LRC）", "なくてもよい", "edit"], ["cover", "ジャケット", "なくてもよい", "image"],
];
const IMP_ACCEPT = { lyrics: ".lrc,.txt", cover: "image/jpeg,image/png,image/webp" };
const isLyricFile = f => /\.(lrc|txt)$/i.test(f.name), isImageFile = f => /\.(jpe?g|png|webp)$/i.test(f.name);
const impFits = (slot, f) => slot === "lyrics" ? isLyricFile(f) : slot === "cover" ? isImageFile(f) : isAudio(f);
// ファイル名から役割を見る。上から順に確かめる（「带和声伴奏」は伴奏、「去和声人声」はメイン）
const IMP_ROLES = [
  ["inst", "(?:[带帶无無去]和[声聲]|[纯純]|ハモリ入り|ハモリなし)?(?:伴奏|インスト(?:ゥルメンタル)?|カラオケ|オフボーカル|[无無去]人[声聲])|(?<![a-z])(?:instrumental|inst|karaoke|accompaniment|backing[ _-]*track|(?:off|no|minus)[ _-]*vocals?)(?![a-z])"],
  ["lead", "[去无無]和[声聲][人干]?[声聲]|干声|主唱|メイン(?:ボーカル)?|(?<![a-z])lead(?:[ _-]*vocals?)?(?![a-z])"],
  ["backing", "和[声聲]|ハモリ|コーラス|(?<![a-z])(?:harmony|harmonies|backing(?:[ _-]*vocals?)?)(?![a-z])"],
  ["lead", "人[声聲]|ボーカル|(?<![a-z])(?:vocals?|acapella)(?![a-z])"],
].map(([role, words]) => [role,
  new RegExp(`(?<=.)[\\s_]*[(（\\[【]\\s*(?:${words})\\s*[)）\\]】].*$`, "i"),  // 曲名_(Vocals)_モデル名
  new RegExp(`^[(（\\[【]\\s*(?:${words})\\s*[)）\\]】]`, "i"),                // 【伴奏】曲名
  new RegExp(`[\\s_\\-－–.]*(?:${words})\\s*$`, "i"),                          // 曲名 伴奏
  new RegExp(`^(?:${words})\\s*[_\\-－–.]\\s*`, "i")]);                             // 伴奏 - 曲名
function impParse(f) {
  const path = f._path || f.webkitRelativePath || "", dir = path.split("/").slice(0, -1).join("/");
  let base = f.name.replace(/\.[^.]+$/, ""), role = isLyricFile(f) ? "lyrics" : isImageFile(f) ? "cover" : null;
  if (role) base = base.replace(/^(cover|folder|front|lyrics?|歌词|歌詞|封面|ジャケット)$/i, "");
  search: for (const pos of [1, 2, 3, 4]) for (const r of IMP_ROLES) if (r[pos].test(base)) {  // 曲名の途中の言葉（「和声的…」など）は見ない
    if (!role) role = r[0];
    base = base.replace(r[pos], ""); break search;
  }
  base = base.replace(/[\s_\-－–.]+$/, "").trim();
  return { f, dir, role, base, key: base.toLowerCase().replace(/[\s_\-－–.()（）]+/g, "") };
}
function impNames(base) {
  const m = base.match(/^(.+?)(?:\s+[-–]\s+|－)(.+)$/) || base.match(/^([^-]+)-([^-]+)$/);
  return m ? { artist: m[1].trim(), title: m[2].trim() } : { artist: "", title: base };
}
function impGroup(files) {
  const groups = [], parsed = files.map(impParse), norm = s => s.toLowerCase().replace(/[\s_\-－–.()（）]+/g, "");
  for (const p of parsed.filter(p => isAudio(p.f))) {
    const key = p.key || `/${p.dir}`;
    let g = groups.find(g => g.key === key && g.dir === p.dir) || groups.find(g => g.key === key && !(p.role && g.files[p.role]));
    if (!g || (p.role && g.files[p.role])) {
      const names = impNames(p.base || p.dir.split("/").pop() || "");
      groups.push(g = { key, dir: p.dir, ...names, files: {}, rest: [] });
    }
    if (p.role) g.files[p.role] = p.f; else g.rest.push(p.f);
  }
  // 名前から役割がわからない音声は、伴奏が空いているときだけ伴奏に。分離する前の原曲かもしれないので、声の欄には入れない
  const left = [];
  groups.forEach(g => { for (const f of g.rest) { if (g.files.inst) left.push(f); else g.files.inst = f; } delete g.rest; });
  for (const p of parsed.filter(p => !isAudio(p.f))) {
    const same = groups.filter(g => g.dir === p.dir);
    const g = groups.find(g => p.key && g.key === p.key) || groups.find(g => p.key && (norm(g.title) === p.key || norm(impNames(p.base).title) === norm(g.title)))
      || (same.length === 1 ? same[0] : groups.length === 1 ? groups[0] : null);
    if (g && !g.files[p.role]) g.files[p.role] = p.f; else left.push(p.f);
  }
  return { groups, left };
}
let impSongs = [], impBusy = false, impSeq = 0;
const impNew = (g = {}) => ({ id: ++impSeq, title: g.title || "", artist: g.artist || "", files: g.files || {}, status: "", message: "" });
const impEmpty = s => !s.title && !s.artist && !Object.keys(s.files).length;
async function viewImport() {
  if (!impBusy) impSongs = impSongs.filter(s => s.status !== "done");
  if (!impSongs.length) impSongs = [impNew()];
  $("#view").innerHTML = `
    <div class="page-head"><div><div class="eyebrow">${icon("up")} IMPORT</div><h1 class="page-title">曲の取り込み</h1>
      <p class="page-lead">自分で用意した伴奏・ボーカル・歌詞・ジャケットを、分離せずにそのままライブラリへ入れます。元のファイルは変わりません。</p></div>
      <div class="head-actions"><a class="btn" href="#/separate">${icon("chip")}まだ分離していない曲はこちら</a></div></div>
    <div class="drop imp-drop" id="impDrop" tabindex="0" role="button" aria-label="取り込むファイルを選ぶ">${icon("up")}<b>ファイルやフォルダをここにドラッグ</b>
      <span class="muted small">何曲分でもまとめて入れられます。ファイル名を見て、曲ごとに自動で振り分けます。</span>
      <span class="drop-btns"><button type="button" class="btn sm" id="impPick">${icon("note")}ファイルを選ぶ（複数可）</button><button type="button" class="btn sm" id="impPickDir">${icon("lib")}フォルダを選ぶ</button></span></div>
    <input type="file" id="impFiles" multiple hidden accept="audio/*,.flac,.m4a,.ogg,.aac,.aiff,.aif,.wav,.mp3,.lrc,.txt,image/jpeg,image/png,image/webp">
    <input type="file" id="impDir" webkitdirectory multiple hidden><input type="file" id="impOne" hidden>
    <div class="imp-list" id="impList"></div>
    <div class="imp-foot"><button class="btn" id="impAdd">${icon("plus")}曲を手で追加</button><span class="muted small" id="impNote"></span><button class="btn primary" id="impGo">${icon("up")}<span></span></button></div>`;
  const add = files => {
    if (impBusy) return toast("取り込みが終わるまでお待ちください");
    const ok = files.filter(f => isAudio(f) || isLyricFile(f) || isImageFile(f));
    const { groups, left } = impGroup(ok);
    if (!groups.length && left.length) {  // 歌詞やジャケットだけ：伴奏がある最後の曲へ
      const s = [...impSongs].reverse().find(s => s.status !== "done");
      left.splice(0).forEach(f => { const k = isLyricFile(f) ? "lyrics" : "cover"; if (s && !s.files[k]) s.files[k] = f; else left.push(f); });
    }
    if (groups.length) impSongs = impSongs.filter(s => !impEmpty(s)).concat(groups.map(impNew));
    const n = left.length + files.length - ok.length;
    if (n) toast(`どの曲のものかわからないファイル ${n} 個は入れませんでした`, true);
    renderImport();
  };
  const drop = $("#impDrop");
  drop.onclick = e => { if (!e.target.closest("button")) $("#impFiles").click(); };
  drop.onkeydown = e => { if (e.target === drop && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); $("#impFiles").click(); } };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = async e => { e.preventDefault(); drop.classList.remove("over"); add(await droppedFiles(e.dataTransfer)); };
  $("#impPick").onclick = () => $("#impFiles").click();
  $("#impPickDir").onclick = () => $("#impDir").click();
  $("#impFiles").onchange = $("#impDir").onchange = e => { add([...e.target.files]); e.target.value = ""; };
  $("#impAdd").onclick = () => { impSongs.push(impNew()); renderImport(); };
  $("#impGo").onclick = runImport;
  renderImport();
}
function renderImport() {
  const box = $("#impList"); if (!box) return;
  box.innerHTML = impSongs.map(s => {
    const lock = impBusy || s.status === "done";
    return `<section class="box imp-song ${s.status}" data-song="${s.id}">
      <div class="imp-top"><input type="text" data-f="title" placeholder="曲名（必須）" aria-label="曲名" value="${esc(s.title)}" ${lock ? "disabled" : ""}>
        <input type="text" data-f="artist" placeholder="アーティスト" aria-label="アーティスト" value="${esc(s.artist)}" ${lock ? "disabled" : ""}>
        ${s.status === "done" ? `<button class="btn sm primary" data-open="${s.track}">${icon("play")}再生する</button>` : `<button class="btn sm ghost" data-rm ${lock ? "disabled" : ""}>外す</button>`}</div>
      <div class="imp-slots">${IMP_SLOTS.map(([k, name, need, ic]) => { const f = s.files[k]; return `<div class="imp-slot ${f ? "has" : ""}"><button type="button" data-slot="${k}" ${lock ? "disabled" : ""}>${icon(f ? "check" : ic)}<span><b>${name}</b><small ${f ? 'translate="no"' : ""} title="${f ? esc(f.name) : ""}">${f ? esc(f.name) : need}</small></span></button>${f && !lock ? `<button type="button" class="x" data-clear="${k}" aria-label="ファイルを外す">×</button>` : ""}</div>`; }).join("")}</div>
      ${s.message ? `<p class="imp-msg" role="status">${esc(s.message)}</p>` : ""}</section>`;
  }).join("");
  bindOpen(box);
  $$("[data-song]", box).forEach(el => {
    const s = impSongs.find(x => x.id === +el.dataset.song);
    const put = (k, f) => {
      if (!impFits(k, f)) return toast("この欄には使えない形式のファイルです", true);
      s.files[k] = f; s.status = s.message = "";
      if (!s.title && k !== "cover") Object.assign(s, impNames(impParse(f).base));
      renderImport();
    };
    $$("[data-f]", el).forEach(i => i.oninput = () => { s[i.dataset.f] = i.value; impFoot(); });
    $$("[data-rm]", el).forEach(b => b.onclick = () => { impSongs = impSongs.filter(x => x !== s); if (!impSongs.length) impSongs = [impNew()]; renderImport(); });
    $$("[data-clear]", el).forEach(b => b.onclick = () => { delete s.files[b.dataset.clear]; renderImport(); });
    $$("[data-slot]", el).forEach(b => {
      const k = b.dataset.slot;
      b.onclick = () => { const one = $("#impOne"); one.accept = IMP_ACCEPT[k] || "audio/*,.flac,.m4a,.ogg,.aac,.aiff,.aif,.wav,.mp3"; one.value = ""; one.onchange = () => { if (one.files[0]) put(k, one.files[0]); }; one.click(); };
      b.ondragover = e => { e.preventDefault(); b.classList.add("over"); };
      b.ondragleave = () => b.classList.remove("over");
      b.ondrop = e => { e.preventDefault(); b.classList.remove("over"); if (e.dataTransfer.files[0]) put(k, e.dataTransfer.files[0]); };
    });
  });
  impFoot();
}
const impReady = s => s.status !== "done" && s.title.trim() && s.files.inst;
function impFoot() {
  const go = $("#impGo"); if (!go) return;
  const n = impSongs.filter(impReady).length, bad = impSongs.filter(s => s.status !== "done" && !impEmpty(s) && !impReady(s)).length;
  go.disabled = impBusy || !n;
  $("span", go).textContent = impBusy ? "取り込み中…" : `${n} 曲をライブラリに入れる`;
  $("#impNote").textContent = bad ? `曲名か伴奏が足りない曲が ${bad} 曲あります` : "";
}
async function runImport() {
  if (impBusy) return;
  impBusy = true; let ok = 0, ng = 0;
  for (const s of impSongs.filter(impReady)) {
    s.status = "busy"; s.message = "取り込んで、キーと BPM を調べています"; renderImport();
    const fd = new FormData();
    fd.append("title", s.title.trim()); fd.append("artist", s.artist.trim());
    Object.entries(s.files).forEach(([k, f]) => fd.append(k, f, f.name));
    try {
      const r = await api("/api/import", { method: "POST", body: fd });
      s.status = "done"; s.track = r.track.id; s.message = r.warnings[0] || "ライブラリに入れました"; s.files = Object.fromEntries(Object.entries(s.files).map(([k, f]) => [k, { name: f.name }])); ok++;
    } catch (e) { s.status = "error"; s.message = e.message; ng++; }
    renderImport();
  }
  impBusy = false;
  await refreshTracks(); renderImport();
  if (ok) toast(`${ok} 曲をライブラリに入れました`);
  if (ng) toast(`${ng} 曲は取り込めませんでした`, true);
}

// ---------- ライブラリ ----------
async function viewLibrary() {
  await refreshTracks();
  state.playlists = await api("/api/playlists").catch(() => []);
  if (state.plFilter !== "all" && !state.playlists.some(p => p.id === state.plFilter)) state.plFilter = "all";
  state.picked.clear();
  $("#view").innerHTML = `
    <div class="page-head"><div><div class="eyebrow">${icon("lib")} YOUR LIBRARY</div><h1 class="page-title">ライブラリ</h1>
      <p class="page-lead">分離した曲は Hamoru Beat フォルダの data に保存されています。歌単を作って曲を分けておけます。</p></div>
      <div class="head-actions"><a class="btn" href="#/separate">${icon("chip")}曲を分離する</a><a class="btn primary" href="#/import">${icon("up")}分離済みの曲を取り込む</a></div></div>
    <div class="pl-bar" id="plBar"></div>
    <div class="bulk" id="bulk" hidden></div>
    <div class="box" style="padding:6px 8px"><table class="lib"><thead><tr><th class="pick-col"><input type="checkbox" id="pickAll" aria-label="すべて選ぶ"></th><th>曲</th><th>長さ</th><th>キー</th><th>BPM</th><th>分け方</th><th>状態</th><th></th></tr></thead><tbody id="libBody"></tbody></table></div>`;
  $("#pickAll").onchange = e => { visibleTracks().forEach(t => e.target.checked ? state.picked.add(t.id) : state.picked.delete(t.id)); renderLibraryRows(); };
  renderPlBar();
  renderLibraryRows();
  restoreLibPos();
}
// ライブラリの見ていた位置を覚える（DEVLOG #88）。歌単ごとに「いちばん上に見えていた曲」で覚えるので、
// 曲が増えてもずれない。アプリを閉じても残る。検索中の位置は覚えない。
const LIB_POS = "hamoru.libPos";
let libPos = {}, libPosTick = 0, libPosSave = 0;
try { libPos = JSON.parse(localStorage.getItem(LIB_POS)) || {}; } catch {}
function rememberLibPos() {
  libPosTick = 0;
  const body = $("#libBody"), view = $("#view");
  if (!body || state.query) return;
  const top = view.getBoundingClientRect().top;
  const row = view.scrollTop > 0 && $$("tr[data-row]", body).find(r => r.getBoundingClientRect().bottom > top);
  libPos[state.plFilter] = row ? { id: row.dataset.row, off: Math.round(row.getBoundingClientRect().top - top), y: Math.round(view.scrollTop) } : { y: 0 };
  clearTimeout(libPosSave);
  libPosSave = setTimeout(() => { try { localStorage.setItem(LIB_POS, JSON.stringify(libPos)); } catch {} }, 150);
}
function restoreLibPos() {
  const view = $("#view"), p = state.query ? null : libPos[state.plFilter];
  view.scrollTop = p?.y || 0;
  const row = p?.id && $(`#libBody tr[data-row="${p.id}"]`);
  if (row) view.scrollTop += row.getBoundingClientRect().top - view.getBoundingClientRect().top - p.off;
}
$("#view").addEventListener("scroll", () => { if (!libPosTick) libPosTick = requestAnimationFrame(rememberLibPos); }, { passive: true });
// ---------- 歌単（v1.3・DEVLOG #64） ----------
function visibleTracks() {
  const q = state.query.toLowerCase();
  const pl = state.playlists.find(p => p.id === state.plFilter);
  let rows = state.tracks.filter(t => !q || `${t.title} ${t.artist}`.toLowerCase().includes(q));
  if (pl) { const order = new Map(pl.tracks.map((id, i) => [id, i])); rows = rows.filter(t => order.has(t.id)).sort((a, b) => order.get(a.id) - order.get(b.id)); }
  return rows;
}
function renderPlBar() {
  const bar = $("#plBar"); if (!bar) return;
  const cur = state.playlists.find(p => p.id === state.plFilter);
  bar.innerHTML = `<div class="pl-tabs" role="tablist">
      <button class="pl-tab" role="tab" data-pl="all" aria-selected="${state.plFilter === "all"}">すべての曲<i>${state.tracks.length}</i></button>
      ${state.playlists.map(p => `<button class="pl-tab" role="tab" data-pl="${p.id}" aria-selected="${state.plFilter === p.id}">${icon("note")}${esc(p.name)}<i>${p.tracks.length}</i></button>`).join("")}
      <button class="pl-tab add" id="plNew">${icon("plus")}新しい歌単</button></div>
    ${cur ? `<div class="pl-tools"><button class="btn sm ghost" id="plRename">${icon("edit")}名前を変える</button><button class="btn sm ghost" id="plDelete">歌単を消す</button></div>` : ""}`;
  $$("[data-pl]", bar).forEach(b => b.onclick = () => { state.plFilter = b.dataset.pl; state.picked.clear(); renderPlBar(); renderLibraryRows(); restoreLibPos(); });
  $("#plNew").onclick = () => playlistNameModal("新しい歌単", "", async name => { const p = await api("/api/playlists", { json: { name } }); state.playlists.push(p); state.plFilter = p.id; renderPlBar(); renderLibraryRows(); toast(`歌単「${name}」を作りました。曲の「歌単へ」から入れられます`); });
  $("#plRename")?.addEventListener("click", () => playlistNameModal("歌単の名前を変える", cur.name, async name => { const p = await api(`/api/playlists/${cur.id}`, { method: "PATCH", json: { name } }); cur.name = p.name; renderPlBar(); }));
  $("#plDelete")?.addEventListener("click", () => {
    const m = modal(`<h3>歌単「${esc(cur.name)}」を消しますか？</h3><p class="muted">歌単だけを消します。曲そのものは消えません。</p><div class="modal-actions"><button class="btn" id="mNo">やめる</button><button class="btn primary" id="mYes">消す</button></div>`);
    $("#mNo").onclick = () => m.close();
    $("#mYes").onclick = async () => { await api(`/api/playlists/${cur.id}`, { method: "DELETE" }); state.playlists = state.playlists.filter(p => p !== cur); state.plFilter = "all"; m.close(); renderPlBar(); renderLibraryRows(); toast("歌単を消しました"); };
  });
}
function playlistNameModal(title, value, onSave) {
  const m = modal(`<h3>${esc(title)}</h3><div class="info-form"><label>歌単の名前<input id="plName" maxlength="40" value="${esc(value)}" placeholder="例：配信で歌う曲"></label></div>
    <div class="modal-actions"><button class="btn" id="mCancel">キャンセル</button><button class="btn primary" id="mSave">保存する</button></div>`);
  const inp = $("#plName"); inp.focus(); inp.select();
  const save = async () => { const v = inp.value.trim(); if (!v) return toast("名前を入れてください", true); try { await onSave(v); m.close(); } catch (e) { toast(e.message, true); } };
  $("#mSave").onclick = save; inp.onkeydown = e => { if (e.key === "Enter") save(); };
  $("#mCancel").onclick = () => m.close();
}
// 曲（1 曲または選んだ複数曲）を歌単に入れる・外す
function addToPlaylistModal(ids) {
  const name = ids.length === 1 ? `「${esc(state.tracks.find(t => t.id === ids[0])?.title || "")}」` : `選んだ ${ids.length} 曲`;
  const m = modal(`<h3>${name}を歌単に入れる</h3>
    <div class="pl-pick">${state.playlists.length ? state.playlists.map(p => { const has = ids.every(id => p.tracks.includes(id)); return `<label class="ck"><input type="checkbox" data-pp="${p.id}" ${has ? "checked" : ""}> ${esc(p.name)} <small>${p.tracks.length} 曲</small></label>`; }).join("") : `<p class="muted small">まだ歌単がありません。下で作れます。</p>`}</div>
    <div class="pl-newrow"><input id="ppNew" maxlength="40" placeholder="新しい歌単の名前"><button class="btn sm" id="ppAdd">${icon("plus")}作って入れる</button></div>
    <div class="modal-actions"><button class="btn primary" id="mDone">閉じる</button></div>`);
  $$("[data-pp]", m).forEach(cb => cb.onchange = async () => {
    const p = state.playlists.find(x => x.id === cb.dataset.pp);
    const r = await api(`/api/playlists/${p.id}/tracks`, { json: cb.checked ? { add: ids } : { remove: ids } });
    p.tracks = r.tracks; toast(cb.checked ? `「${p.name}」に入れました` : `「${p.name}」から外しました`);
  });
  $("#ppAdd").onclick = async () => {
    const v = $("#ppNew").value.trim(); if (!v) return toast("名前を入れてください", true);
    try { const p = await api("/api/playlists", { json: { name: v } }); const r = await api(`/api/playlists/${p.id}/tracks`, { json: { add: ids } }); p.tracks = r.tracks; state.playlists.push(p); m.close(); toast(`歌単「${v}」を作って入れました`); renderPlBar(); renderLibraryRows(); }
    catch (e) { toast(e.message, true); }
  };
  $("#mDone").onclick = () => { m.close(); state.picked.clear(); renderPlBar(); renderLibraryRows(); };
}
function renderBulk() {
  const bar = $("#bulk"); if (!bar) return;
  const n = state.picked.size; bar.hidden = !n;
  const inPl = state.playlists.find(p => p.id === state.plFilter);
  bar.innerHTML = `<b>${n} 曲を選択中</b><button class="btn sm primary" id="bulkAdd">${icon("plus")}歌単に入れる</button>${inPl ? `<button class="btn sm" id="bulkRemove">この歌単から外す</button>` : ""}<button class="btn sm ghost" id="bulkClear">選択をやめる</button>`;
  $("#bulkAdd").onclick = () => addToPlaylistModal([...state.picked]);
  $("#bulkRemove")?.addEventListener("click", async () => { const r = await api(`/api/playlists/${inPl.id}/tracks`, { json: { remove: [...state.picked] } }); inPl.tracks = r.tracks; state.picked.clear(); renderPlBar(); renderLibraryRows(); toast("歌単から外しました"); });
  $("#bulkClear").onclick = () => { state.picked.clear(); renderLibraryRows(); };
}
function renderLibraryRows() {
  const body = $("#libBody"); if (!body) return;
  const rows = visibleTracks();
  const pl = state.playlists.find(p => p.id === state.plFilter);
  body.innerHTML = rows.length ? rows.map(t => `<tr data-row="${t.id}" class="${state.picked.has(t.id) ? "picked" : ""}">
    <td class="pick-col"><input type="checkbox" data-pick="${t.id}" ${state.picked.has(t.id) ? "checked" : ""} aria-label="${esc(t.title)} を選ぶ"></td>
    <td><div class="t-title"><div class="cover mini" style="${coverStyle(t.title)}">${coverArt(t)}${t.status === "done" ? `<button class="row-play" data-play="${t.id}" aria-label="再生">${icon("play")}</button><span class="eq" aria-hidden="true"><i></i><i></i><i></i></span>` : ""}</div><div><b>${esc(t.title)}</b><div class="muted small">${esc(t.artist || "—")}</div></div></div></td>
    <td class="muted">${t.duration ? mmss(t.duration) : "—"}</td><td>${t.key ? esc(t.key.label) : "—"}</td><td>${t.key?.bpm ? Math.round(t.key.bpm) : "—"}</td><td>${MODE_LABEL[t.options?.mode] || "—"}</td>
    <td>${t.status === "done" ? `<span class="tag ok">完了</span>` : t.status === "error" ? `<span class="tag amber">失敗</span>` : `<span class="tag ice">${t.progress || 0}%</span>`}</td>
    <td style="text-align:right;white-space:nowrap"><button class="btn sm ghost" data-addpl="${t.id}" title="歌単に入れる・外す">${icon("plus")}歌単へ</button> ${t.status === "done" ? `<button class="btn sm" data-open="${t.id}">開く</button>` : ""} <button class="btn sm ghost" data-del="${t.id}" aria-label="${esc(t.title)} を削除">削除</button></td></tr>`).join("")
    : `<tr><td colspan="8" class="empty">${state.query ? `「${esc(state.query)}」に一致する曲はありません` : pl ? `歌単「${esc(pl.name)}」はまだ空です。曲の「歌単へ」から入れられます` : "まだ曲がありません"}</td></tr>`;
  bindOpen(body);
  $$("[data-play]", body).forEach(b => b.onclick = e => { e.stopPropagation(); playInPlace(b.dataset.play); });
  $$("[data-pick]", body).forEach(cb => cb.onchange = () => { cb.checked ? state.picked.add(cb.dataset.pick) : state.picked.delete(cb.dataset.pick); cb.closest("tr").classList.toggle("picked", cb.checked); renderBulk(); syncPickAll(); });
  $$("[data-addpl]", body).forEach(b => b.onclick = () => addToPlaylistModal([b.dataset.addpl]));
  syncNowRows(); renderBulk(); syncPickAll();
  $$("[data-del]", body).forEach(b => b.onclick = () => {
    const t = state.tracks.find(x => x.id === b.dataset.del);
    const m = modal(`<h3>「${esc(t.title)}」を削除しますか？</h3><p class="muted">分離したトラックと歌詞もまとめて削除されます。元には戻せません。</p><div class="modal-actions"><button class="btn" id="mNo">やめる</button><button class="btn primary" id="mYes">削除する</button></div>`);
    $("#mNo").onclick = () => m.close();
    $("#mYes").onclick = async () => { await api(`/api/tracks/${t.id}`, { method: "DELETE" }); if (state.track?.id === t.id) { engine.stop(true); state.track = null; updateNowPlaying(); } m.close(); await refreshTracks(); state.playlists = await api("/api/playlists").catch(() => state.playlists); renderPlBar(); renderLibraryRows(); toast("削除しました"); };
  });
}
function syncPickAll() { const all = $("#pickAll"); if (!all) return; const v = visibleTracks(); all.checked = v.length > 0 && v.every(t => state.picked.has(t.id)); all.indeterminate = !all.checked && v.some(t => state.picked.has(t.id)); }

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
    ["done", "v1.3 歌詞とジャケットの取り込み", "曲名・アーティスト完全一致の時間付き歌詞とジャケットを自動で"],
    ["done", "v1.3 AI で歌詞の時間合わせ", "時間のない歌詞を、分離したボーカルに合わせて LRC に"],
    ["done", "v1.3 ライブラリの使い勝手", "歌単・その場で再生・フォルダごとの分離・不具合の報告"],
    ["done", "v1.4 表示言語の切り替え", "画面の文字を日本語・中文・English から選べる"],
    ["done", "v1.4 ふりがな", "日本語の歌詞の漢字に読みを表示。歌の読みは曲ごとに直せる"],
    ["done", "v1.5 かんたんインストール", "インストーラーを開くだけ。部品は GPU に合わせて自動でダウンロード"],
    ["done", "v1.5 一括更新", "新しい版が出たらお知らせ。押すだけで更新"],
    ["done", "v1.6 高音質の再生", "出力先を選べて、排他モードなら Windows のミキサーを通さない"],
    ["plan", "v1.7 音程ガイド・採点／録音", "分離したボーカルとマイクの声を比べる。伴奏を流しながら録音"],
    ["plan", "v1.8 パート別のハモリ切り替え・字幕スタイル・背景画像", "区間ごとにハモリを予約。スタイル20種類以上"],
    ["plan", "v1.9 スマホをリモコンに", "QR コードを読むだけで、配信中にスマホから操作"],
    ["plan", "OBS での通しテスト", "v1.x の最後に、配信の流れで配信用歌詞を確かめる"],
  ]},
  { phase: "v2.x ― 第3期", note: "配信ツールとして仕上げる", items: [
    ["plan", "高音質出力", "WASAPI 排他モード、24bit / 192kHz"],
    ["plan", "デスクトップ歌詞・ショートカット", "配信中にキー操作だけでハモリやトラックを切り替え"],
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
    general: `<section class="box"><h2 class="box-title">${icon("lang")}表示言語</h2><p class="box-desc">画面の文字の言語です。歌詞や曲名は翻訳されません。</p>
      <div class="theme-row"><span class="theme-lab" translate="no">Language / 语言</span><div class="seg" translate="no">${[["ja", "日本語"], ["zh", "中文"], ["en", "English"]].map(([k, n]) => `<button data-uilang="${k}" aria-pressed="${(window.HamoruI18n?.lang || "ja") === k}">${n}</button>`).join("")}</div></div></section>
      <section class="box"><h2 class="box-title">${icon("spark")}見た目</h2><p class="box-desc">画面の明るさとアクセント色を選べます。アクセント色は、選択中の項目・主なボタン・オンになっているスイッチなどに使われます。</p>
      <div class="theme-row"><span class="theme-lab">明るさ</span><div class="seg"><button data-mode="dark" aria-pressed="${(s.theme?.mode || "dark") === "dark"}">ダーク</button><button data-mode="light" aria-pressed="${s.theme?.mode === "light"}">ライト</button></div></div>
      <div class="theme-row"><span class="theme-lab">アクセント色</span><div class="accents">${ACCENTS.map(([k, name, c]) => `<button class="accent-opt" data-accent="${k}" aria-pressed="${(s.theme?.accent || "sakura") === k}" style="--sw:${c}"><i></i><span>${name}</span></button>`).join("")}</div></div></section>
      <section class="box"><h2 class="box-title">${icon("expand")}起動時のウィンドウの大きさ</h2><p class="box-desc">アプリを開いたときの幅と高さです。使っている途中は自由に変えられますが、その大きさは覚えません。次に起動したときから反映されます。</p>
      <div class="theme-row"><span class="theme-lab">大きさ</span><div class="seg"><button data-winmode="auto" aria-pressed="${(s.window?.mode || "auto") === "auto"}">自動（画面に合わせる）</button><button data-winmode="fixed" aria-pressed="${s.window?.mode === "fixed"}">指定する</button></div></div>
      <div class="theme-row win-fixed" ${s.window?.mode === "fixed" ? "" : "hidden"}><span class="theme-lab">幅 × 高さ</span>
        <div class="win-size"><select id="winPreset" aria-label="よく使う大きさ"><option value="">よく使う大きさから選ぶ</option>${[[1280, 800], [1366, 768], [1440, 900], [1600, 900], [1600, 1000], [1920, 1080]].map(([w, h]) => `<option value="${w}x${h}">${w} × ${h}</option>`).join("")}</select>
          <label class="num"><small>幅</small><input type="number" id="winW" min="1100" max="3840" step="10" value="${s.window?.width || 1440}" aria-label="幅"><small>px</small></label><span class="x">×</span><label class="num"><small>高さ</small><input type="number" id="winH" min="700" max="2160" step="10" value="${s.window?.height || 900}" aria-label="高さ"><small>px</small></label></div></div>
      <div class="theme-row win-fixed set-actions" ${s.window?.mode === "fixed" ? "" : "hidden"}><span class="theme-lab"></span><div class="win-btns"><button class="btn sm" id="winCurrent" ${window.pywebview?.api ? "" : "hidden"}>今の大きさを使う</button><button class="btn sm primary" id="winSave">保存</button></div></div></section>
      <section class="box"><h2 class="box-title">${icon("lang")}訳詞の言語</h2><p class="box-desc">再生画面と配信用歌詞の両方に反映されます。訳は曲ごとに保存され、切り替えても消えません。</p>
      <div class="theme-row"><span class="theme-lab">表示する訳</span><div class="seg"><button data-lang="ja" aria-pressed="${s.language === "ja"}">日本語（原文＋日本語訳）</button><button data-lang="zh" aria-pressed="${s.language === "zh"}">中文（原文＋中文翻译）</button></div></div></section>
      <section class="box"><h2 class="box-title">${icon("search")}歌詞とジャケットの自動取り込み</h2><p class="box-desc">分離が終わったら、曲名とアーティスト名で歌詞（LRCLIB）とジャケット（iTunes・Cover Art Archive）を探し、まちがいなく同じ曲だとわかるとき（曲名が一致し、長さの差が 3 秒以内）だけ自動で付けます。送るのは曲名・アーティスト名だけで、音声は送りません。自分で入れた歌詞や、曲に埋め込まれていたジャケットは上書きしません。</p>
      <div class="theme-row"><span class="theme-lab">自動で探す</span><div class="seg"><button data-automatch="1" aria-pressed="${s.auto_match !== false}">オン</button><button data-automatch="0" aria-pressed="${s.auto_match === false}">オフ</button></div></div></section>`,
    translate: `<section class="box"><h2 class="box-title">${icon("spark")}自動翻訳（Claude API）</h2><p class="box-desc">API キーはこのパソコンの data/settings.json にだけ保存されます。翻訳するときだけ、歌詞の文字が Anthropic の API に送られます。キーがなくても、訳詞の手入力は使えます。</p>
      <div class="theme-row"><span class="theme-lab">API キー</span><div class="key-row"><input type="password" id="apiKey" placeholder="${s.has_api_key ? "保存済み（変更する場合のみ入力）" : "sk-ant-…"}" autocomplete="off"><button class="btn primary" id="saveKey">保存</button>${s.has_api_key ? `<button class="btn ghost" id="delKey">削除</button>` : ""}</div></div>
      <div class="theme-row"><span class="theme-lab">状態</span><span>${sys?.translation_ready ? `<span class="tag ok">使えます</span>` : `<span class="tag">未設定</span>`}</span></div></section>`,
    device: `<section class="box"><h2 class="box-title">${icon("vol")}音声の出力</h2><p class="box-desc">伴奏を鳴らす出力先です。配信に伴奏を乗せたいときは声卡の伴奏用の出力、自分の耳だけで聞きたいときは監聴用の出力を選びます。排他モードは Windows のミキサーを通さず、音をそのまま声卡へ送ります（ほかのアプリの音はその出力から出なくなります）。</p>
      <div id="audioOut"><div class="muted small">読み込み中…</div></div></section>
      <section class="box"><h2 class="box-title">${icon("chip")}処理環境</h2>
      <div class="srow"><span>GPU</span><span class="muted">${sys?.devices?.cuda ? esc(sys.devices.gpu_name || "NVIDIA GPU") : "見つかりません（CPU で処理）"}</span></div>
      <div class="srow"><span>保存先</span><span class="muted">Hamoru Beat ／ data</span></div>
      <div class="srow"><span>入れ方</span><span class="muted">${sys?.installed ? "インストーラー版" : "開発版（Python を自分で用意）"}</span></div>
      <div class="srow"><span>分離エンジン</span><span class="muted">audio-separator（UVR / RoFormer モデル）</span></div>
      <div class="srow"><span>キー解析</span><span class="muted">librosa ＋ Krumhansl–Schmuckler 法</span></div></section>`,
    about: `<section class="box"><h2 class="box-title"><span class="title-logo"><img src="/assets/icon.svg" alt=""></span>Hamoru Beat v${esc(sys?.version || "")}</h2>
      <p class="box-desc">歌配信をする自分自身の不便さから作り始めた、個人制作のオープンソースです。</p>
      <div class="theme-row"><span class="theme-lab">開発</span><span>遊星（YUSEI）</span></div>
      <div class="theme-row"><span class="theme-lab">ソースコード</span><a class="link" href="https://github.com/kyouki0104/hamoru-beat" target="_blank" rel="noopener">github.com/kyouki0104/hamoru-beat</a></div>
      <div class="theme-row"><span class="theme-lab">使っている技術</span><span class="muted">音源分離に audio-separator（MIT）と Ultimate Vocal Remover コミュニティのモデル、解析に librosa（ISC）</span></div>
      <div class="theme-row"><span class="theme-lab">対応していないもの</span><span class="muted">配信サービスの暗号化された音源</span></div></section>
      <section class="box"><h2 class="box-title">${icon("up")}更新</h2><p class="box-desc">起動したときに、GitHub に新しい版が出ていないかを調べます（1 日 1 回まで）。送るのは問い合わせだけで、曲や設定は送りません。</p>
      <div class="theme-row"><span class="theme-lab">新しい版のお知らせ</span><div class="seg"><button data-updcheck="1" aria-pressed="${s.update_check !== false}">オン</button><button data-updcheck="0" aria-pressed="${s.update_check === false}">オフ</button></div></div>
      <div class="theme-row"><span class="theme-lab">今の版</span><span>v${esc(sys?.version || "")} <button class="btn sm" id="updNow">${icon("refresh")}今すぐ確認</button></span></div></section>`,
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
  if ($("#audioOut")) renderAudioOut();
  $$("[data-updcheck]").forEach(b => b.onclick = async () => { await saveSettings({ update_check: b.dataset.updcheck === "1" }); viewSettings(); });
  if ($("#updNow")) $("#updNow").onclick = async () => {
    await saveSettings({ skip_version: "" });
    const u = await checkUpdate(true);
    if (!u) toast("確認できませんでした（インターネットの接続を確かめてください）", true);
    else if (!u.newer) toast(`いまの v${u.current} がいちばん新しい版です`);
  };
  $$("[data-uilang]").forEach(b => b.onclick = async () => { const l = b.dataset.uilang; window.HamoruI18n?.setLang(l); await saveSettings({ ui_lang: l }); viewSettings(); toast("表示言語を変更しました"); });
  $$("[data-automatch]").forEach(b => b.onclick = async () => { await saveSettings({ auto_match: b.dataset.automatch === "1" }); viewSettings(); });
  $$("[data-lang]").forEach(b => b.onclick = async () => { await saveSettings({ language: b.dataset.lang }); viewSettings(); toast("訳詞の言語を変更しました"); if (state.track) loadLyrics(); });
  $("#saveKey")?.addEventListener("click", async () => {
    const v = $("#apiKey").value.trim(); if (!v) return toast("API キーを入力してください", true);
    await saveSettings({ anthropic_api_key: v }); state.system = await api("/api/system"); toast("API キーを保存しました"); viewSettings();
  });
  $("#delKey")?.addEventListener("click", async () => { await saveSettings({ anthropic_api_key: "" }); state.system = await api("/api/system"); toast("API キーを削除しました"); viewSettings(); });
}

// v1.6：音声の出力先と排他モード（DEVLOG #80）
async function renderAudioOut(refresh = false) {
  const box = $("#audioOut"); if (!box) return;
  let d; try { d = await api(`/api/audio/devices${refresh ? "?refresh=1" : ""}`); } catch (e) { box.innerHTML = `<div class="muted small">${esc(e.message)}</div>`; return; }
  if (!d.available) { box.innerHTML = `<div class="muted small">高音質の再生に必要な部品（sounddevice）が入っていません。今は Windows の既定の出力で再生しています。</div>`; return; }
  const a = d.audio || {}, st = d.status || {}, def = d.devices.find(x => x.default);
  box.innerHTML = `<div class="theme-row"><span class="theme-lab">出力先</span><div class="key-row"><select id="audDev" aria-label="出力先">
      <option value="">Windows の既定${def ? `（${esc(def.name)}）` : ""}</option>
      ${d.devices.map(x => `<option value="${esc(x.name)}" ${a.device === x.name ? "selected" : ""} translate="no">${esc(x.name)}</option>`).join("")}</select>
      <button class="btn sm" id="audRefresh">${icon("refresh")}一覧を更新</button></div></div>
    <div class="theme-row"><span class="theme-lab">モード</span><div class="seg"><button data-excl="0" aria-pressed="${!a.exclusive}">共有（ほかのアプリと一緒に鳴る）</button><button data-excl="1" aria-pressed="${!!a.exclusive}">排他（高音質）</button></div></div>
    <div class="theme-row"><span class="theme-lab">いまの状態</span><span class="muted">${st.open ? `<span translate="no">${esc(st.device)} ・ </span><span>${st.mode === "exclusive" ? "排他" : "共有"}</span><span translate="no"> ・ ${st.samplerate / 1000} kHz ・ </span><span>遅延 ${st.latency_ms} ms</span>` : "まだ開いていません（曲を再生すると開きます）"}</span></div>
    ${d.error ? `<div class="theme-row"><span class="theme-lab"></span><span class="tag">${esc(d.error)}</span></div>` : ""}
    ${a.exclusive && !d.error && (d.devices.find(x => x.name === (a.device || def?.name)) || {}).exclusive_allowed === false ? `<div class="theme-row"><span class="theme-lab"></span><span class="tag">Windows の設定で、この出力の排他モードが許可されていません。「サウンド」の設定（Win＋R で mmsys.cpl）→「再生」でこの出力を右クリック →「プロパティ」→「詳細」で、「アプリケーションによりこのデバイスを排他的に制御できるようにする」にチェックを入れてください</span></div>` : ""}`;
  const save = async patch => {
    try { const r = await api("/api/audio/output", { json: { device: a.device || "", exclusive: !!a.exclusive, ...patch } }); if (r.error) toast(r.error, true); else toast("出力先を変更しました"); }
    catch (e) { toast(e.message, true); }
    renderAudioOut();
  };
  $("#audDev").onchange = e => save({ device: e.target.value });
  $$("[data-excl]").forEach(b => b.onclick = () => save({ exclusive: b.dataset.excl === "1" }));
  $("#audRefresh").onclick = () => renderAudioOut(true);
}

// ---------- 新しい版のお知らせと一括更新（v1.5・DEVLOG #74） ----------
const sleep = ms => new Promise(r => setTimeout(r, ms));
const mb = n => (n / 1048576).toFixed(n > 104857600 ? 0 : 1);
let updInfo = null;
async function checkUpdate(force = false) {
  try { updInfo = await api(`/api/update${force ? "?force=1" : ""}`); } catch { return null; }
  if (updInfo.newer && (!updInfo.skipped || force)) showUpdateCard();
  return updInfo;
}
function showUpdateCard() {
  let card = $("#updCard");
  if (!card) { card = document.createElement("div"); card.id = "updCard"; card.className = "upd-card"; card.setAttribute("role", "status"); document.body.append(card); }
  const u = updInfo;
  card.innerHTML = `<button class="upd-x" id="updX" aria-label="閉じる">×</button>
    <div class="upd-head"><span class="upd-ic">${icon("up")}</span><div><b>新しい版 v${esc(u.latest)} が出ました</b><small>いまは v${esc(u.current)}</small></div></div>
    <div class="upd-body" id="updBody">
      ${u.can_auto ? `<p class="upd-note">ダウンロードしたら Hamoru Beat をいったん閉じて更新し、終わると開き直します。曲・歌詞・設定はそのまま残ります。</p>` : `<p class="upd-note">${u.installed ? "" : "開発版では自動で更新しません。git で新しいコードを取り込んでください。"}</p>`}
      <div class="upd-actions">
        ${u.can_auto ? `<button class="btn primary sm" id="updGo">${icon("up")}今すぐ更新（${mb(u.size)} MB）</button>` : `<button class="btn primary sm" id="updPage">${icon("ext")}ダウンロードのページを開く</button>`}
        <button class="btn sm" id="updNotes">${icon("ext")}更新内容</button>
      </div>
      <button class="linkbtn upd-skip" id="updSkip">この版は知らせない</button>
    </div>`;
  card.classList.add("show");
  const open = () => window.open(u.url, "_blank", "noopener");
  $("#updX").onclick = () => card.classList.remove("show");
  $("#updNotes").onclick = open;
  if ($("#updPage")) $("#updPage").onclick = open;
  $("#updSkip").onclick = async () => { await saveSettings({ skip_version: u.latest }); card.classList.remove("show"); toast("この版のお知らせを止めました（設定から確認できます）"); };
  if ($("#updGo")) $("#updGo").onclick = startUpdate;
}
async function startUpdate() {
  if (engine.playing) { engine.toggle(); onEngineChange(); }
  try { await api("/api/update/download", { method: "POST" }); } catch (e) { return toast(e.message, true); }
  const body = $("#updBody");
  const draw = st => {
    const pct = st.total ? Math.min(100, st.done / st.total * 100) : 0;
    body.innerHTML = `<p class="upd-note">${st.state === "ready" ? "インストーラーを開きます。Hamoru Beat はいったん閉じ、更新が終わると開き直します…" : "インストーラーをダウンロードしています…"}</p>
      <div class="upd-bar"><i style="width:${pct.toFixed(1)}%"></i></div><small class="muted">${mb(st.done || 0)} / ${mb(st.total || 0)} MB</small>`;
  };
  for (;;) {
    let st; try { st = await api("/api/update/status"); } catch { await sleep(1000); continue; }
    if (st.state === "failed") {
      body.innerHTML = `<p class="upd-note err">うまくいきませんでした：${esc(st.error || "")}</p><div class="upd-actions"><button class="btn primary sm" id="updRetry">${icon("refresh")}もう一度</button><button class="btn sm" id="updPage2">${icon("ext")}ダウンロードのページを開く</button></div>`;
      $("#updRetry").onclick = startUpdate; $("#updPage2").onclick = () => window.open(updInfo.url, "_blank", "noopener");
      return;
    }
    draw(st);
    if (st.state === "ready") break;
    await sleep(400);
  }
  await sleep(1200);
  try { await api("/api/update/install", { method: "POST" }); } catch (e) { toast(e.message, true); }
}

// ---------- 起動 ----------
(async function boot() {
  try { [state.settings, state.system] = await Promise.all([api("/api/settings"), api("/api/system")]); }
  catch { $("#view").innerHTML = `<div class="box empty">サーバーに接続できません。run.py が起動しているか確認してください。</div>`; return; }
  applyTheme(state.settings.theme);
  if (state.settings.ui_lang && window.HamoruI18n && HamoruI18n.lang !== state.settings.ui_lang) HamoruI18n.setLang(state.settings.ui_lang);
  setupAppWindow();  // pywebviewready が先に来ていた場合
  const d = state.system.devices;
  $("#deviceChip").innerHTML = `<div class="avatar">${icon("chip")}</div><div><b>${d.cuda ? "GPU で処理" : "CPU で処理"}</b><span>${esc(d.cuda ? d.gpu_name || "NVIDIA GPU" : "GPU なし")}</span></div>`;
  // v1.6：sounddevice があれば Python 側で再生する。なければ今までどおり Web Audio（DEVLOG #80）
  try { if ((await api("/api/player")).available) engine = new NativeEngine(); } catch {}
  live.connect();
  try {  // 前に閉じたときの音量・ミュート（v2.1・DEVLOG #94）
    const p = await api("/api/playback");
    Object.assign(engine.levels, p.levels); engine.muted = { ...p.muted };
    engine.setMaster(p.master); $("#master").value = Math.round(p.master * 100); syncQuick();
  } catch { engine.setMaster(0.85); }
  await refreshTracks(); await route();
  requestAnimationFrame(tick);
  setTimeout(() => checkUpdate(), 4000);  // 起動の邪魔をしないよう少し待ってから
})();
