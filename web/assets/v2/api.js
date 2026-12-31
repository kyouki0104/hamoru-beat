/* 和后端来往：把曲库、播放、歌词、分类、歌单、设置取进 S，再把 S 里改动的部分送回去。
   做法：每一项都记着「上次和后端一致时的样子」（镜子）。画面改了 S → 和镜子不同 → 送出去；后端变了 → 写进 S 和镜子。
   所以页面里的按钮只管改 S，不用各自写请求。 */
const E = { tid: null, t: 0, at: 0, run: false, rate: 1 };   // 播放器现在的曲子和时钟
const SY = { gpu: false, dev: "CPU", ver: "", data: "", library: "", env: "", models: "", ready: false, amd: { gpu: "", ready: false, running: false, error: "" } }, RM = {}, LOGS = { app: "", sep: "", client: "" };
const RS = { state: "idle", paused: false, count: 0, time: 0, begin: 0, peak: 0, clipped: false, midi: null, last: null, msg: "" };
const winApi = () => window.pywebview?.api;

/* ---------- 请求 ---------- */
const jaMap = (() => { const m = new Map(), pat = []; for (const [k, v] of Object.entries(window.HAMORU_DICT || {})) { if (!v?.[0]) continue; if (/\{\d\}/.test(k)) { const o = []; pat.push([new RegExp("^" + k.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{(\d)\}/g, (_, n) => { o.push(+n); return "([\\s\\S]+?)"; }) + "$"), v, o]); } else m.set(k, v); } return { m, pat }; })();
const jaTxt = t => { t = String(t || "").trim(); if (UI.lang === "ja") return t; const l = UI.lang === "en" ? 1 : 0; if (jaMap.m.has(t)) return jaMap.m.get(t)[l]; for (const [re, v, o] of jaMap.pat) { const x = re.exec(t); if (x) return v[l].replace(/\{(\d)\}/g, (_, n) => x[o.indexOf(+n) + 1] ?? ""); } return t; };
const api = async (u, o) => { let r; try { r = await fetch(u, o); } catch { throw Object.assign(new Error("连不上 Hamoru Beat，请确认软件还开着"), { net: 1 }); } const j = await r.json().catch(() => null); if (!r.ok) throw Object.assign(new Error(typeof j?.detail === "string" ? jaTxt(j.detail) : "这一步没有成功"), { status: r.status, api: 1 }); return j; };
const send = (m, u, b) => api(u, { method: m, headers: { "content-type": "application/json" }, body: b === undefined ? undefined : JSON.stringify(b) });
const post = (u, b = {}) => send("POST", u, b), patch = (u, b) => send("PATCH", u, b), put = (u, b) => send("PUT", u, b), del = u => send("DELETE", u);
const up = (u, f) => { const d = new FormData(); for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== null) d.append(k, v); return api(u, { method: "POST", body: d }); };
const seenErr = new Set(), logErr = e => { const m = String(e?.stack || e).slice(0, 1500); if (seenErr.has(m) || seenErr.size > 30) return; seenErr.add(m); fetch("/api/client-log", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ msg: m, page: "v2 " + location.hash }) }).catch(() => {}); };
addEventListener("unhandledrejection", e => { const r = e.reason; if (r?.api || r?.net) { toast(r.message); e.preventDefault(); } else logErr(r); });
addEventListener("error", e => logErr(e.error || e.message));

/* ---------- 什么时候重画：正在拖滑条、开着下拉框时先等一等 ---------- */
let holding = false, selAt = 0, wantDraw = false;
addEventListener("pointerdown", e => { holding = true; if (e.target.tagName === "SELECT") selAt = performance.now(); }, true);
for (const k of ["pointerup", "pointercancel", "blur"]) addEventListener(k, () => { holding = false; if (wantDraw) setTimeout(draw, 30); }, true);
document.addEventListener("change", e => { if (e.target.tagName === "SELECT") selAt = 0; }, true);
const draw = () => { if (holding || from || document.activeElement?.tagName === "SELECT" && performance.now() - selAt < 6000) { wantDraw = true; return; } wantDraw = false; render(); };
setInterval(() => { if (wantDraw) draw(); }, 500);

/* ---------- 曲库 ---------- */
const byTid = new Map(), MS = new Map(), jobSeen = new Map();
let sent = 0, trackSig = "", ctxIds = null;
const ctxList = () => { const l = (ctxIds || []).filter(i => songs[i] && !songs[i].gone); return l.length && l.includes(S.cur) ? l : playable().map(s => s.id); };
const tidOf = i => songs[i]?.tid;
const fillSong = t => {
  let id = byTid.get(t.id), s = songs[id];
  if (!s) { s = { id: songs.length, tid: t.id, like: false, cat: "", tags: [], n: 0, n7: 0, sec: 0, sec7: 0, last: 0 }; songs.push(s); byTid.set(t.id, s.id); MS.set(t.id, { like: false, cat: "" }); }
  const m = MS.get(t.id), take = (k, v) => { if (m[k] === undefined || s[k] === m[k]) s[k] = v; m[k] = v; };
  take("t", t.title || "未命名"); take("a", t.artist || ""); take("al", t.album || ""); take("off", -(t.lyric_offset || 0) || 0); take("ks", t.key_shift || 0);
  const st = t.stems || [];
  Object.assign(s, { d: t.duration || 0, cov: t.has_cover ? 1 : 0, rev: t.cover_rev || 0, store: t.has_cover && /^https:\/\//.test(t.cover_store_url || "") ? t.cover_store_url : "", ly: t.has_lyrics ? 1 : 0, plain: !!t.has_plain_lyrics, raw: !!t.raw, stems: st.length,
    has: { lead: st.includes("lead"), harm: st.includes("backing"), inst: st.includes("inst") }, type: t.raw ? "未分离" : st.includes("lead") ? "伴奏＋人声" : "伴奏", cal: !!t.calibrated, al0: t.align?.status || "", alp: t.align?.progress || 0, at: t.created_at || 0, gone: false });
  s.key0 = [t.has_lyrics, t.align?.status, t.calibrated, t.match?.status, t.cover_rev].join(); return s;
};
async function tracksLoad(force) {
  const q = sent, l = await api("/api/tracks"); if (q !== sent && !force) return;
  const sig = JSON.stringify(l); if (sig === trackSig && !force) return; trackSig = sig;
  const all = new Set(l.map(t => t.id)); songs.forEach(s => { if (s.tid && !all.has(s.tid)) { s.gone = true; const m = MS.get(s.tid); if (m) m.gone = true; } });
  [...l].reverse().forEach(t => { if (t.status === "done" || byTid.has(t.id)) fillSong(t); });
  /* 分离队列：还没送出去的 + 后端正在做的 + 这次做完的 */
  const wait = S.jobs.filter(j => j.file && !j.tid), srv = [];
  [...l].reverse().forEach(t => { const run = ["queued", "processing"].includes(t.status), bad = t.status === "error"; if (run) jobSeen.set(t.id, 1); if (!run && !bad && !jobSeen.has(t.id)) return;
    if (t.status === "done" && jobSeen.get(t.id) === 1) { jobSeen.set(t.id, 2); toast(t.sep_error ? `「${t.title}」没有分离成功，原来的歌还在` : `「${t.title}」分离完成`); }
    if (t.status === "done" && t.sep_error) { srv.push(Object.assign([t.title, 0, 1], { tid: t.id, again: 1, err: t.sep_error })); }
    else srv.push(Object.assign([t.title + (t.artist ? " - " + t.artist : ""), t.status === "done" ? 100 : bad ? 0 : Math.min(99, Math.max(t.status === "processing" ? 1 : 0, Math.round(t.progress || 0))), bad ? 1 : 0], { tid: t.id, err: t.error, again: !!t.options?.again })); });
  jobSeen.forEach((v, k) => { if (!all.has(k)) jobSeen.delete(k); });
  S.jobs = [...srv.filter(j => jobSeen.get(j.tid) !== 3), ...wait]; S.sepOn = srv.some(j => !j[2] && j[1] < 100) || S.jobs.some(j => j.sending);
  lyCheck(); draw();
}

/* ---------- 歌词：当前这首 ---------- */
let lyKey = "", lyRaw = null, lyOf = -2; const lyNow = () => { if (lyOf !== S.cur) lyCheck().catch(e => toast(e.message)); };
const setLines = (l, d) => { lyr.length = LT.length = LE.length = 0; const f = l.filter(x => x.text.trim()); f.forEach(x => { const k = l.indexOf(x); lyr.push([esc(x.text), esc(x.translation || "")]); LT.push(x.time); LE.push(l[k + 1]?.time ?? Math.min(d || 1e9, x.time + 5)); }); };
async function lyCheck(force) {
  lyOf = S.cur; const s = cur(), key = s.tid + "|" + s.key0; if (key === lyKey && !force) return; lyKey = key; const same = lyRaw?.tid === s.tid;
  if (!same) { lyr.length = LT.length = LE.length = 0; secDef.length = 0; notes.length = 0; S.sec = []; M.sec = "[]"; lyRaw = null; hmL = lastL = -1; }
  if (s.ly && !lyr.length) { lyr.push(["…", ""]); LT.push(0); LE.push(1); }
  if (!s.tid) return;
  const d = await api(`/api/tracks/${s.tid}/lyrics?lang=zh`); if (cur() !== s || lyKey !== key) return;
  const l = d.lines.map(x => ({ ...x, time: x.time - (d.offset || 0) })); lyRaw = { tid: s.tid, l, src: d }; setLines(l, s.d); if (!lyr.length) s.ly = 0;
  lastL = hmL = -1; lastBox = null; draw(); relayLy(d, s);
  if (l.some(x => /[ぁ-んァ-ヶ]/.test(x.text))) post(`/api/tracks/${s.tid}/furigana`, { lines: l.filter(x => x.text.trim()).map(x => x.text) }).then(r => { if (cur() !== s || lyKey !== key || r.lines.length !== lyr.length) return; r.lines.forEach((x, i) => { lyr[i][0] = x.map(([w, y]) => y ? `<ruby>${esc(w)}<rt>${esc(y)}</rt></ruby>` : esc(w)).join(""); }); lastL = hmL = -1; draw(); }, () => {});
  if (!same) { api(`/api/tracks/${s.tid}/sections`).then(r => { if (cur() === s) secFill(r.sections); }); pitchLoad(s); }
}
const secFill = l => { secDef.length = 0; l.forEach((x, i) => secDef.push([`${mmss(x.start)}–${mmss(x.end)}`, x.start, x.end])); S.sec = l.map(x => x.on ? 1 : 0); M.sec = JSON.stringify(S.sec); draw(); };
/* 歌词改了以后，马上告诉 /live 和桌面歌词窗口（平时由后端自己推） */
let lyWs = null; const relayLy = (d, s) => { const go = () => { lyWs.send(JSON.stringify({ type: "lyrics", track_id: s.tid, title: s.t, artist: s.a, lines: d.lines, offset: d.offset || 0, user_offset: -s.off })); lyWs.send(JSON.stringify({ type: "state", track_id: s.tid, t: S.p * s.d, playing: E.run, offset: -s.off, rate: E.rate || 1 })); }; if (E.tid !== s.tid) return; if (lyWs?.readyState === 1) return go(); lyWs = new WebSocket(`ws://${location.host}/ws/live`); lyWs.onopen = go; };

/* ---------- 原唱的音高 ---------- */
let pitchMid = 60, sungAt = [];
/* 每 20 毫秒一个音高 → 一条条音符。颤音、滑音和换气不切开；音高稳定地变了才算下一个音（DEVLOG #126） */
const midOf = a => { const b = [...a].sort((x, y) => x - y); return b[b.length >> 1]; };
const toNotes = (midi, hop) => {
  const m = midi.map(v => v > 0 ? v : 0), F = s => Math.round(s / hop), out = [];
  for (let i = 0, last = -1; i < m.length; i++) if (m[i]) { if (last >= 0 && i - last > 1 && i - last <= F(.16) && Math.abs(m[i] - m[last]) < 3) m.fill(m[last], last + 1, i); last = i; }
  const q = m.map((v, i) => v && midOf(m.slice(Math.max(0, i - 4), i + 5).filter(Boolean)));
  const hold = F(.1); let st = -1, ref = 0, off = 0;
  const end = i => { if (st >= 0 && i > st) out.push({ a: st, b: i, n: midOf(q.slice(st, i)) }); st = -1; off = 0; };
  q.forEach((v, i) => {
    if (!v) return end(i);
    if (st < 0) { st = i; ref = v; return; }
    if (Math.abs(v - ref) <= .8) { off = 0; ref += (v - ref) / Math.min(i - st + 1, 25); return; }
    if (++off >= hold) { const at = i - off + 1; end(at); st = at; ref = midOf(q.slice(at, i + 1)); }
  }); end(q.length);
  /* 太短的碎片并进挨着的、音高最近的音；孤零零的就不画 */
  for (let i = 0; i < out.length; i++) { const o = out[i]; if (o.b - o.a >= F(.14)) continue; const l = out[i - 1], r = out[i + 1], dl = l && o.a - l.b <= F(.06) ? Math.abs(l.n - o.n) : 99, dr = r && r.a - o.b <= F(.06) ? Math.abs(r.n - o.n) : 99; if (Math.min(dl, dr) <= 2.5) { if (dl <= dr) l.b = o.b; else r.a = o.a; } else if (o.b - o.a >= F(.1)) continue; out.splice(i--, 1); }
  const r = []; for (const o of out) { const l = r.at(-1); if (l && o.a - l.b <= F(.22)) { if (Math.abs(o.n - l.n) < .8) { l.n = (l.n * (l.b - l.a) + o.n * (o.b - o.a)) / (l.b - l.a + o.b - o.a); l.b = o.b; continue; } l.b = o.a; } r.push({ ...o }); }
  return r.map(o => ({ a: o.a * hop, b: o.b * hop, n: o.n }));
};
let pitchDone = null; const pitchLoad = async s => { sungAt = []; pitchDone = null; if (!s.has?.lead) return; const d = await api(`/api/tracks/${s.tid}/pitch`).catch(() => null); if (!d || cur() !== s) return; notes.length = 0; for (const o of toNotes(d.midi, d.hop)) notes.push({ ...o, n: o.n + (s.ks || 0) }); pitchMid = notes.length ? midOf(notes.map(x => x.n)) : 60; pitchDone = s; draw(); };
const PX = 110, ny = n => 112 - (n - pitchMid) * 7, nm = n => NN[(Math.round(n) % 12 + 12) % 12] + (Math.floor(Math.round(n) / 12) - 1);
const pitchSvg = (id, fit) => notes.length || S.pmicOn || S.recOpen ? `<svg viewBox="0 0 900 220" preserveAspectRatio="${fit ? "none" : "xMidYMid slice"}" role="img" aria-label="音高图，横条是原唱，线是你唱的"><g id="${id}">${notes.map(o => `<rect x="${(o.a * PX).toFixed(1)}" y="${ny(o.n).toFixed(1)}" width="${((o.b - o.a) * PX).toFixed(1)}" height="${fit ? S.pl1 * 220 / S.ph1 : S.pl1}" rx="${S.pl1 / 2}" ry="${(fit ? S.pl1 * 220 / S.ph1 : S.pl1) / 2}" fill="${S.pc1}"/>`).join("")}<path id="${id}p" fill="none" stroke="${S.pc2}" stroke-width="${S.pw1}" ${fit ? `vector-effect="non-scaling-stroke"` : ""}/></g><path d="M${fit ? 150 : 330} 0V220" stroke="${S.pc3}" ${fit ? `vector-effect="non-scaling-stroke" stroke-width="2"` : ""}/></svg><div class="pnow"><small>现在的音高</small><b id="${id}n">–</b></div>` : `<p class="pnl">${cur().has?.lead && pitchDone === cur() ? "这条人声里没有找到清楚的旋律；打开跟唱可以看自己的音高。" : cur().has?.lead ? "正在读取原唱的音高，第一次要等一会儿…" : "这首歌没有原唱分轨，看不到旋律；打开跟唱可以看自己的音高。"}</p>`;
const pitchMove = (id, on) => { const g = $("#" + id); if (!g) return; const t = S.p * cur().d; g.setAttribute("transform", `translate(${((S.ppos === "底部" && id === "pg" ? 150 : 330) - t * PX).toFixed(1)} 0)`); const h = $("#" + id + "p"); if (h && on && h._n !== sungAt.length) { h._n = sungAt.length; let last = -9; h.setAttribute("d", sungAt.slice(-400).map(([a, n]) => { const c = a - last < .35 && a >= last ? "L" : "M"; last = a; return `${c}${(a * PX).toFixed(1)} ${(ny(n) + S.pl1 / 2).toFixed(1)}`; }).join("")); } const o = notes.find(o => t >= o.a && t <= o.b), v = on && RS.midi ? RS.midi : o?.n; $(`#${id}n`).textContent = v ? nm(v) : "–"; };
/* 唱的音高：差八度也画到旋律附近 */
const sing = () => { if (!RS.midi || !E.run) return; const t = S.p * cur().d, o = notes.find(o => t >= o.a - .1 && t <= o.b + .1), m = o ? o.n : pitchMid; let v = RS.midi; while (v - m > 6) v -= 12; while (m - v > 6) v += 12; if (sungAt.length && t < sungAt.at(-1)[0] - 1) sungAt = []; sungAt.push([t, v]); };

/* ---------- 播放：时钟 ---------- */
const M = { cur: -1, play: false }, LOOP = { stop: "stop", order: "next", loop: "loop", one: "one", shuffle: "shuffle" }, LOOP2 = Object.fromEntries(Object.entries(LOOP).map(([a, b]) => [b, a])), STEM = { lead: "lead", harm: "backing", inst: "inst" };
let lastP = 0, seekTo = null, takeOn = "";
const recBusy = () => S.state === "rec" || S.state === "pause" || S.cd > 0;
const clock = st => { E.t = st.time; E.at = performance.now(); E.run = st.playing; E.rate = st.rate || 1; };
const nowT = () => E.t + (E.run ? (performance.now() - E.at) / 1000 * E.rate : 0);
const tick = () => { const s = cur(); if (takeOn || !s.d) return; if (S.p !== lastP) { if (E.tid === s.tid && !recBusy()) { seekTo = S.p * s.d; E.t = seekTo; E.at = performance.now(); } lastP = S.p; } if (E.tid === s.tid) S.p = lastP = Math.min(1, Math.max(0, nowT() / s.d)); };
setInterval(() => { tick(); if (S.play || E.run || S.micT || S.pmicOn || recBusy() || S.mp) paint(); flush(); }, 80);

/* 后端 → 画面 */
const keep = (k, v) => { if (S[k] === M[k] && S[k] !== v) { S[k] = v; M[k] = v; return 1; } if (M[k] === undefined) { S[k] = M[k] = v; return 1; } if (S[k] === v) M[k] = v; return 0; };
function take(st) {
  let ch = 0; const tid = st.track_id || null, pr = st.prefs;
  const o = st.output, f = o.open ? `${o.mode === "exclusive" ? "独占" : "共享"} ${o.samplerate / 1000}KHZ` : ""; if (S.outfmt !== f && f) { S.outfmt = f; ch = 1; } if ((S.aerr || "") !== (st.error || "")) { S.aerr = st.error || ""; ch = 1; }
  if (st.available === false && !S.noaudio) { S.noaudio = 1; toast("缺少播放用的组件（sounddevice），请重新安装或修复"); }
  ch += keep("vol", Math.round(pr.master * 100)); ch += keep("muted", !!st.silent); ch += keep("loop", LOOP2[pr.end] || "order"); ch += keep("rate", st.rate.toFixed(2).replace(/(\.\d)0$/, "$1"));
  for (const [k, b] of Object.entries(STEM)) { ch += keep("v" + k, Math.round((pr.levels[b] ?? 1) * 100)); ch += keep(k, !pr.muted[b]); }
  const q = st.queue.map(t => byTid.get(t)).filter(i => i !== undefined); if (JSON.stringify(S.queue) === M.queue || M.queue === undefined) { if (JSON.stringify(q) !== M.queue) { S.queue = q; M.queue = JSON.stringify(q); ch = 1; } }
  if (tid?.startsWith("take:")) { takeOn = tid; if (S.mp === M.mp && S.mp !== st.playing) { S.mp = M.mp = st.playing; ch = 1; } if (st.duration && !(holding && document.activeElement?.id === "mxs")) S.mpos = MP.last = Math.round(st.time / st.duration * 1000); E.tid = tid; return ch; }
  { const j = JSON.stringify(st.loop || null); if (JSON.stringify(S.ab) !== j) { S.ab = st.loop || null; ch = 1; } }
  takeOn = ""; if (recBusy()) { E.tid = tid; clock(st); S.play = M.play = st.playing; return ch; }
  if (tid !== E.tid) { E.tid = tid; S.abA = null; if (tid && S.cur === M.cur) { const i = byTid.get(tid); if (i === undefined) tracksLoad(1); else if (i !== S.cur) { S.cur = M.cur = i; S.recent = [i, ...S.recent.filter(x => x !== i)].slice(0, 6); lyCheck(); setTimeout(playsLoad, 400); } ch = 1; } clock(st); S.p = lastP = cur().d ? Math.min(1, st.time / cur().d) : 0; }
  if (S.play === M.play && S.play !== st.playing) { S.play = M.play = st.playing; ch = 1; }
  if (E.run !== st.playing || Math.abs(nowT() - st.time) > .2) clock(st); else E.rate = st.rate || 1; return ch;
}
let busy = false, polling = false;
async function poll() { if (busy || polling || document.hidden && !E.run) return; polling = true; const q = sent; try { const st = await api("/api/player"); if (q === sent && !busy && S.cur === M.cur && take(st)) draw(); S.offline = 0; } catch (e) { if (!S.offline) { S.offline = 1; toast(e.message); } } polling = false; }

/* ---------- 画面 → 后端 ---------- */
const VK = "side hm hs hfs hv hr accent dark bg bgk plist lytool ppos psty pc1 pc2 pc3 pw1 pl1 ph1 lfs lcol lfont lay ruby zh mix pitch pmic spd glow gap dim tools fmt wl wr wpit wbig pans preset mixSafe mixDir mfmt simple sdev sq smode flow msel mmore sexp spre spres same auto cover2 sepCat inlib guide irun icat calm low cvm cvs autofull dockfx scale dbl vstep dprev dmore hiddenToo bsort lside lset kmore tab guided oldNo skipOld shT shB shC shDraw shNote pxL pxS pxG pxU pxA pxN pxD".split(" ");
const uiBag = () => ({ view: Object.fromEntries(VK.map(k => [k, S[k]])), likes: songs.filter(s => s.like && !s.gone).map(s => s.tid), order: ord.filter(i => songs[i] && !songs[i].gone).map(tidOf), catOrder: [...S.cats], names: Object.fromEntries(songs.filter(s => s.t0 && !s.gone).map(s => [s.tid, s.t0])), livePresets: { list: S.lsets, saved }, sepPre: SP });
const SP = {};   // 分离预设：名字 → 设置
const catId = {};
const liveOut = () => ({ orientation: S.dir === "v" ? "vertical" : "horizontal", bg: EN.lbg[S.lbg] || "none", font: EN.font[S.lft] || "yahei", pos: EN.pos[S.lpos] || "bottom", align: EN.al[S.lal] || "center", ...Object.fromEntries(Object.entries(LV).map(([a, b]) => [b, typeof S[a] === "number" ? r2(S[a]) : S[a]])) });
const deskOut = () => ({ on: S.desk, locked: S.lock, size: S.dfs, color: S.dcol, layout: EN.dlay[S.dlay] || "scroll", align: EN.al[S.dal], font: EN.font[S.dft], bg: S.dbg, fx: { bgm: S.dbgm === "封面氛围" ? "cover" : "clear", glow: EN.glow[S.dglow], pos: S.dpos === "规整排布" ? "even" : "natural", cut: EN.dcut[S.dcut], geo: S.dgeo, next: S.dnx, max: +S.dmax, gap: S.dgap, tilt: S.dtilt, weight: S.dwt, big: S.dbig, speed: S.dspd, dim: S.ddim, keep: S.dkeep, cal: S.dcal } });
const ACTS = ["play", "prev", "next", "desk", "volup", "voldown", "mute", "forward", "back", "lead", "inst", "window"], MB = { "鼠标侧键 1": "MouseBack", "鼠标侧键 2": "MouseForward", 鼠标中键: "MouseMiddle" };
const kOut = k => { const p = k.split("+"), l = p.pop() || "+"; return [...p, MB[l] || l].join("+"); }, kIn = k => { for (const [a, b] of Object.entries(MB)) k = k.replace(b, a); return k; };
const keysOut = () => ({ app_on: S.kin, global_on: S.kglob, app: Object.fromEntries(ACTS.map((a, i) => [a, kOut(hotKeys[i][0])])), global: Object.fromEntries(ACTS.map((a, i) => [a, kOut(hotKeys[i][1])])) });
const CHV = { "声道 1（单声道）": "1", "声道 2（单声道）": "2", "声道 1/2（立体声）": "stereo" };
const recOut = () => ({ device: S.rmic === MICS[0] ? "" : S.rmic, channel: CHV[S.rch] || "1", countdown: S.count, monitor: S.mMic / 100, levels: { inst: S.mInst / 100, backing: S.mHarm / 100, lead: S.mLead / 100 } });
const aoOut = () => ({ device: S.ao === "系统默认输出" ? "" : S.ao, exclusive: !!S.aex, pair: Math.max(0, CHO.indexOf(S.ac)) });
const SYNC = [
  /* 播放器：换歌 → 位置 → 播放 / 暂停 */
  async () => { if (recBusy()) return; const s = cur();
    if (S.play && takeOn) { S.mp = M.mp = false; takeOn = ""; E.tid = null; M.play = false; }
    if (S.cur !== M.cur) { M.cur = S.cur; lyCheck(); if (!s.tid) return; await loadCur(s); }
    else if (S.play && s.tid && E.tid !== s.tid && !takeOn) await loadCur(s);
    if (seekTo !== null && E.tid === s.tid) { const t = seekTo; seekTo = null; sent++; clock(await post("/api/player/cmd", { action: "seek", time: t })); }
    if (S.play !== M.play) { if (!s.tid) { S.play = false; toast("先从曲库里选一首歌"); return; } M.play = S.play; sent++; const st = await post("/api/player/cmd", { action: S.play ? "play" : "pause" }); clock(st); E.run = S.play; if (S.play && st.error && !st.playing) toast(jaTxt(st.error)); } },
  /* 音量、开关、播完以后、倍速、静音、队列 */
  async () => { const b = {}, lv = {}, mu = {}; if (S.vol !== M.vol) { M.vol = S.vol; b.master = S.vol / 100; } for (const [k, n] of Object.entries(STEM)) { if (S["v" + k] !== M["v" + k]) { M["v" + k] = S["v" + k]; lv[n] = S["v" + k] / 100; } if (S[k] !== M[k]) { M[k] = S[k]; mu[n] = !S[k]; } } if (Object.keys(lv).length) b.levels = lv; if (Object.keys(mu).length) b.muted = mu; if (S.loop !== M.loop) { M.loop = S.loop; b.end = LOOP[S.loop]; }
    if (Object.keys(b).length) { sent++; await post("/api/playback", b); } if (S.muted !== M.muted) { M.muted = S.muted; sent++; await post("/api/player/cmd", { action: "silent", muted: S.muted }); } },
  async () => { if (S.rate === M.rate) return; M.rate = S.rate; sent++; if (+S.rate !== 1 || E.rate !== 1) toast(`正在换成 ${S.rate}×…`); clock(await post("/api/player/cmd", { action: "rate", value: +S.rate })); },
  async () => { const q = JSON.stringify(S.queue); if (q === M.queue) return; M.queue = q; sent++; await put("/api/queue", { track_ids: S.queue.map(tidOf) }); },
  /* 歌曲：删除、改名、偏移、分类 */
  async () => { const mv = {}; for (const s of songs) { const m = MS.get(s.tid); if (!m) continue; if (s.gone) { if (!m.gone) { m.gone = true; sent++; await del("/api/tracks/" + s.tid); } continue; }
      const p = {}; if (s.t !== m.t) p.title = m.t = s.t; if (s.a !== m.a) p.artist = m.a = s.a; if (s.al !== m.al) p.album = m.al = s.al; if (s.off !== m.off) { m.off = s.off; p.lyric_offset = r2(-s.off); } if (s.ks !== m.ks) p.key_shift = m.ks = s.ks;
      if (Object.keys(p).length) { sent++; await patch("/api/tracks/" + s.tid, p); if (p.key_shift !== undefined && s === cur()) pitchLoad(s); if (p.lyric_offset !== undefined && lyRaw?.tid === s.tid) relayLy(lyRaw.src, s); }
      if (s.cat !== m.cat) { const k = m.cat + "\n" + s.cat; (mv[k] ||= []).push(s.tid); m.cat = s.cat; } }
    for (const c of S.cats) if (!catId[c]) { sent++; catId[c] = (await post("/api/playlists", { name: c })).id; }
    for (const [k, ids] of Object.entries(mv)) { const [a, b] = k.split("\n"); sent++; await post("/api/playlists/move", { track_ids: ids, to: catId[b] || "", frm: catId[a] ? [catId[a]] : [] }); }
    for (const c of Object.keys(catId)) if (!S.cats.includes(c)) { const id = catId[c]; delete catId[c]; sent++; await del("/api/playlists/" + id); } },
  /* 和声段落 */
  async () => { const j = JSON.stringify(S.sec.map(x => x ? 1 : 0)); if (j === M.sec || !secDef.length) return; M.sec = j; sent++; await put(`/api/tracks/${cur().tid}/sections`, { sections: secDef.map(([, a, b], i) => ({ start: a, end: b, on: !!S.sec[i] })) }); },
  /* 投屏、桌面歌词 */
  async () => { const j = JSON.stringify(liveOut()); if (j === M.live) return; M.live = j; await post("/api/settings", { live: JSON.parse(j) }); },
  async () => { if (S.lon === M.lon) return; const on = S.lon; try { S.lon = M.lon = (await post("/api/live/window", { on })).on; } catch (e) { S.lon = M.lon = false; toast(S.host ? e.message : "投屏窗口要在软件里打开；在浏览器里可以直接打开投屏地址"); } draw(); },
  async () => { if (S.dcal && cur().tid) await voLoad(cur().tid); },
  async () => { const j = JSON.stringify(deskOut()); if (j === M.desk) return; const a = JSON.parse(M.desk), b = JSON.parse(j), p = {}; M.desk = j; for (const k in b) if (JSON.stringify(a[k]) !== JSON.stringify(b[k])) p[k] = b[k]; await post("/api/desk", p); },
  /* 软件设置 */
  async () => { if (S.close !== M.close) { M.close = S.close; await post("/api/background/close", { close: S.close }); } if (S.boot !== M.boot) { M.boot = S.boot; await post("/api/autostart", { on: S.boot }); if (S.boot) toast("下次登录 Windows 时会自动打开"); } if (S.cover2 !== M.cover2) { M.cover2 = S.cover2; await post("/api/settings", { auto_match: S.cover2 }); } },
  async () => { const j = JSON.stringify(keysOut()); if (j === M.keys) return; M.keys = j; try { kState(await post("/api/shortcuts", JSON.parse(j))); } catch (e) { toast(e.message); const b = await api("/api/background"); keysIn(b.shortcuts); draw(); } },
  async () => { const j = JSON.stringify(aoOut()); if (j === M.ao) return; M.ao = j; sent++; const r = await post("/api/audio/output", JSON.parse(j)); S.aerr = r.error || ""; aoPairs(); if (r.error) toast(jaTxt(r.error)); draw(); },
  async () => { const j = JSON.stringify(recOut()); if (j === M.rec) return; const a = JSON.parse(M.rec), b = JSON.parse(j), p = {}; M.rec = j; for (const k in b) if (JSON.stringify(a[k]) !== JSON.stringify(b[k])) p[k] = b[k]; await post("/api/record/prefs", p); },
  async () => { const b = {}; if (S.rem !== M.rem) b.on = M.rem = S.rem; if (S.remR !== M.remR) b.volume = M.remR = S.remR; if (Object.keys(b).length) { remIn(await post("/api/remote", b)); draw(); } },
  async () => { if (M.mdev !== mdevNow() && !Object.keys(S.mdl).length) await modLoad(); },
  async () => { await boardSync(); }, async () => { await mixSync(); }, async () => { await micSync(); },
];
Object.assign(A, {
  key: d => { const s = cur(), n = +d.n; if (!s.tid) return toast("先从曲库里选一首歌"), 1; if (recBusy()) return toast("正在录音，先结束录音"), 1; const v = n ? Math.max(-12, Math.min(12, (s.ks || 0) + n)) : 0; if (v === (s.ks || 0)) return; s.ks = v; if (E.tid === s.tid) toast(v ? `正在换成 ${kn(v)} 个半音…` : "正在换回原调…"); },
  abA: () => { if (E.tid !== cur().tid || !E.tid || recBusy()) return toast("先播放一首歌"), 1; S.abA = Math.max(0, nowT()); if (S.ab) { S.ab = null; wave(abSend)(); } },
  abB: () => { if (S.abA === null) return toast("先按 A 设开头"), 1; const b = nowT(); if (b - S.abA < 1) return toast("结尾要比开头晚 1 秒以上"), 1; S.ab = [S.abA, b]; S.abA = null; return wave(abSend)(); },
  abOff: () => { S.abA = null; if (S.ab) { S.ab = null; wave(abSend)(); } },
});
const abSend = async () => { sent++; const st = await post("/api/player/cmd", { action: "loop", time: S.ab?.[0], value: S.ab?.[1] }); S.ab = st.loop; render(); };
const loadCur = async s => { E.run = false; S.ab = S.abA = null; const p = S.p; sent++; const st = await post("/api/player/load", { track_id: s.tid, context: ctxList().map(tidOf) }); takeOn = ""; E.tid = s.tid; clock(st); M.play = false; if (cur() === s) { if (S.p * s.d > .05) { seekTo = S.p * s.d; E.t = seekTo; } lastP = S.p; } };
let ready = false, uiSig = {}, uiAt = 0;
async function flush() {
  if (busy || !ready) return; busy = true;
  try { for (const f of SYNC) { try { await f(); } catch (e) { if (e.api || e.net) toast(e.message); else { logErr(e); console.error(e); } setTimeout(() => tracksLoad(1).catch(() => {}), 300); } } } finally { busy = false; }
  if (performance.now() - uiAt < 700) return; uiAt = performance.now(); const b = uiBag(), p = {}; for (const k in b) { const j = JSON.stringify(b[k]); if (j !== uiSig[k]) { uiSig[k] = j; p[k] = b[k]; } } if (Object.keys(p).length) patch("/api/ui", p).catch(() => {});
}
document.addEventListener("click", () => setTimeout(flush));

/* ---------- 其他数据 ---------- */
const playsLoad = async () => { const d = await api("/api/plays"); songs.forEach(s => { const x = d[s.tid]; Object.assign(s, x ? { n: x.n, n7: x.n7, sec: x.sec, sec7: x.sec7, last: x.last } : { n: 0, n7: 0, sec: 0, sec7: 0, last: 0 }); }); const l = songs.filter(s => s.last && !s.gone).sort((a, b) => b.last - a.last).map(s => s.id), c = [...new Set([...(S.recent.includes(S.cur) && E.tid ? [S.cur] : []), ...l])].slice(0, 6); if (c.join() !== S.recent.join()) { S.recent = c; draw(); } };
const catsLoad = async (order = []) => { const l = await api("/api/playlists"); for (const k of Object.keys(catId)) delete catId[k]; l.forEach(p => { catId[p.name] = p.id; }); S.cats = [...order.filter(c => catId[c]), ...l.map(p => p.name).filter(c => !order.includes(c))]; const f = new Map(); l.forEach(p => p.tracks.forEach(t => { if (!f.has(t)) f.set(t, p.name); })); songs.forEach(s => { const m = MS.get(s.tid); if (m) s.cat = m.cat = f.get(s.tid) || ""; }); };
const keysIn = v => { S.kin = v.app_on; S.kglob = v.global_on; hotKeys = ACTS.map(a => [kIn(v.app[a] || ""), kIn(v.global[a] || "")]); M.keys = JSON.stringify(keysOut()); };
const kState = b => { ACTS.forEach((a, i) => { KST[i] = b.state[a]; }); draw(); };
const aoPairs = () => { const d = aoDev.find(x => S.ao === "系统默认输出" ? x.default : x.name === S.ao); CHO.length = 0; for (let i = 0; i < (d?.pairs || 1); i++) CHO.push(`声道 ${i * 2 + 1}/${i * 2 + 2}`); if (!CHO.includes(S.ac)) S.ac = CHO[0]; };
let aoDev = []; const aoLoad = async (refresh, first) => { const d = await api("/api/audio/devices" + (refresh ? "?refresh=true" : "")); aoDev = d.devices; OUTS.length = 0; OUTS.push("系统默认输出", ...aoDev.map(x => x.name)); if (first) { S.ao = d.audio.device || OUTS[0]; S.aex = !!d.audio.exclusive; if (!OUTS.includes(S.ao)) OUTS.push(S.ao); aoPairs(); S.ac = CHO[d.audio.pair || 0] || CHO[0]; M.ao = JSON.stringify(aoOut()); } else aoPairs(); return aoDev.length; };
const micLoad = async (refresh, first) => { const d = await api("/api/record/inputs" + (refresh ? "?refresh=true" : "")); MICS.length = 1; MICS.push(...d.inputs.map(x => x.name)); if (first) { const p = d.prefs; S.rmic = p.device || MICS[0]; if (!MICS.includes(S.rmic)) MICS.push(S.rmic); S.rch = rev(CHV, p.channel, CHS[0]); S.count = p.countdown; S.mMic = Math.round(p.monitor * 100); S.mInst = Math.round(p.levels.inst * 100); S.mHarm = Math.round(p.levels.backing * 100); S.mLead = Math.round(p.levels.lead * 100); M.rec = JSON.stringify(recOut()); } };
const remIn = r => { Object.assign(RM, r); S.rem = M.rem = r.on; S.remR = M.remR = r.volume; };
/* AMD 显卡走 DirectML，要先下载一个小组件（DEVLOG #125） */
const AMDV = "AMD 显卡", amdOk = () => !!SY.amd.gpu && SY.amd.ready;
const envNow = () => S.sdev === "CPU" ? "CPU 运行环境" : S.sdev === AMDV && amdOk() || !SY.gpu && amdOk() ? "AMD 显卡环境" : SY.gpu ? "NVIDIA 显卡环境" : "CPU 运行环境";
const sysLoad = async () => { const [s, p, m] = await Promise.all([api("/api/system"), api("/api/paths"), api("/api/dml")]); SY.amd = m; Object.assign(SY, p, { ver: s.version, gpu: s.devices.cuda, dev: s.devices.cuda ? s.devices.gpu_name || "NVIDIA 显卡" : amdOk() ? m.gpu : "CPU", ready: true }); if (S.sdev === AMDV && !amdOk()) S.sdev = "自动选择显卡（推荐）"; S.senv = envNow(); if (m.running) amdWait(); };
let amdOn = false; const amdWait = async () => { if (amdOn) return; amdOn = true; try { while (SY.amd.running) { await new Promise(r => setTimeout(r, 1200)); SY.amd = await api("/api/dml"); } if (SY.amd.ready) { S.sdev = AMDV; await sysLoad(); toast("AMD 加速已经可以用了"); } else if (SY.amd.error) toast(jaTxt(SY.amd.error)); } finally { amdOn = false; render(); } };
const MODI = { vocals_hq: ["高质量人声模型", "人声更干净，要慢一些", ["人声", "伴奏"]], vocals_low: ["快速人声模型", "速度最快，适合低质量推理", ["人声", "伴奏"]], karaoke_hq: ["高质量主唱与和声模型", "主唱与和声分得更干净", ["主唱", "带和声伴奏"]] };
const gbTxt = n => n >= 1e9 ? (n / 1073741824).toFixed(2) + " GB" : n >= 1e6 ? Math.round(n / 1048576) + " MB" : Math.ceil(n / 1024) + " KB";
/* 选了 CPU 时看的是另一组模型。正在下载时先不换，下载完再换 */
const mdevNow = () => S.sdev === "CPU" ? "cpu" : S.sdev === AMDV ? "dml" : "auto";
const modLoad = async () => { if (M.mdev !== mdevNow() && !Object.keys(S.mdl).length) { M.mdev = mdevNow(); S.dls = S.dls.filter(x => !S.mods.some(m => m[6] === x[2])); } const l = await api("/api/models?device=" + M.mdev); S.mods = l.map(m => { const b = S.mods.find(x => x[6] === m.id) || (MODI[m.id] && [MODI[m.id][0], MODI[m.id][1], 0, "", MODI[m.id][2], "", m.id]); return [b[0], b[1], m.ready ? 1 : 0, m.need ? "必装" : "", b[4], m.ready ? "约 " + gbTxt(m.size) : m.state === "failed" ? "下载失败，请再试一次" : "第一次使用前要下载", m.id]; }); if (!S.mods.some(m => m[0] === S.msel)) S.msel = S.mods[0][0];
  S.mdl = {}; l.forEach((m, i) => { if (["waiting", "downloading"].includes(m.state)) S.mdl[i] = m.progress; const d = S.dls.find(x => x[2] === m.id), v = m.ready ? 100 : m.state === "failed" ? -1 : m.progress; if (m.state) { if (d) d[1] = v; else S.dls.push([S.mods[i][0], v, m.id]); } else if (d) { if (m.ready) { if (d[1] !== 100) toast(`${d[0]}已经可以用了`); d[1] = 100; } else S.dls = S.dls.filter(x => x !== d); } }); draw(); return Object.keys(S.mdl).length; };
const sepLoad = async () => { const s = await api("/api/separation"); if (S.paused !== s.paused) { S.paused = s.paused; draw(); } };

/* 界面语言：日语时歌词翻译也用日语，中文时用中文，英语时保持原来的 */
const langSet = (l, set) => { UI.set(l); const b = { ui_lang: UI.lang }; if (l !== "en") b.language = UI.lang; if (!set || Object.keys(b).some(k => set[k] !== b[k])) post("/api/settings", b).then(() => { if (!set) lyCheck(1); }).catch(e => toast(e.message)); S.shB = UI.dflt(S.shB, "点一下歌名旁边的按钮就能复制，发给我点歌"); S.bname = UI.dflt(S.bname, "我的歌单"); };
document.addEventListener("change", e => { if (e.target.dataset.lang !== undefined) { langSet(e.target.value); render(); } });

/* ---------- 开始 ---------- */
async function apiInit() {
  try {
    const [ui, set, bg] = await Promise.all([api("/api/ui"), api("/api/settings"), api("/api/background")]);
    const v = ui.view || {}; for (const k of VK) if (v[k] !== undefined) S[k] = v[k]; if (S.bg === "img") S.img = "/api/ui/bg?v=" + Date.now();
    Object.assign(SP, ui.sepPre || {}); S.lsets = ui.livePresets?.list || S.lsets; Object.assign(saved, ui.livePresets?.saved || {});
    S.host = bg.app; S.lon = M.lon = bg.live; S.close = M.close = bg.close; keysIn(bg.shortcuts); kState(bg); deskIn(bg.desk); M.desk = JSON.stringify(deskOut()); liveIn(set.live); M.live = JSON.stringify(liveOut()); S.cover2 = M.cover2 = set.auto_match !== false;
    langSet(seen() || set.ui_lang !== "ja" ? set.ui_lang : UI.guess(), set);
    await tracksLoad(1); const lk = new Set(ui.likes || []); songs.forEach(s => { s.like = lk.has(s.tid); if (ui.names?.[s.tid]) s.t0 = ui.names[s.tid]; }); const pos = new Map((ui.order || []).map((t, i) => [t, i])); ord = songs.map(s => s.id).sort((a, b) => (pos.get(tidOf(a)) ?? 1e6 + a) - (pos.get(tidOf(b)) ?? 1e6 + b));
    await Promise.all([catsLoad(ui.catOrder), playsLoad(), boardLoad(), takesLoad(), sysLoad(), modLoad(), sepLoad(), aoLoad(false, 1), micLoad(false, 1), api("/api/remote").then(remIn), api("/api/autostart").then(r => { S.boot = M.boot = r.on; })]);
    const st = await api("/api/player"); E.tid = null; S.cur = M.cur = byTid.get(st.track_id) ?? S.recent[0] ?? playable()[0]?.id ?? -1; take(st);
    const b = uiBag(); for (const k in b) uiSig[k] = JSON.stringify(b[k]); ready = true; lyCheck(); render(false);
    if (!seen() && !recBusy()) guide(); if (!S.oldNo) api("/api/oldlib").then(o => { if (o.new) { S.oldlib = o; draw(); } }); updLook(false);
  } catch (e) { toast(e.message); logErr(e); console.error(e); setTimeout(apiInit, 3000); return; }
  setInterval(poll, 400); setInterval(() => { if (!document.hidden) tracksLoad().catch(() => {}); }, 2500); setInterval(() => { if (!document.hidden && (S.v === "sep" || S.jobs.length)) sepLoad().catch(() => {}); }, 2500); setInterval(() => { if (Object.keys(S.mdl).length) modLoad().catch(() => {}); }, 900); setInterval(() => { if (E.run) playsLoad().catch(() => {}); }, 20000);
  setInterval(async () => { if (document.hidden || busy) return; if (S.rem && S.v === "set" && S.tab === "手机遥控") { const j = JSON.stringify(RM); remIn(await api("/api/remote")); if (j !== JSON.stringify(RM)) draw(); } const b = await api("/api/background").catch(() => null); if (!b || busy) return; if (JSON.stringify(deskOut()) === M.desk && (b.desk.on !== S.desk || b.desk.locked !== S.lock)) { S.desk = b.desk.on; S.lock = b.desk.locked; M.desk = JSON.stringify(deskOut()); draw(); } if (S.host !== b.app || S.lon !== b.live) { S.host = b.app; S.lon = M.lon = b.live; draw(); } }, 1500);
}
