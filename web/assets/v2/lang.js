/* 界面语言。页面都用中文写；日语和英语时，把画面上出现的中文按 lang-dict.js 换掉（DEVLOG #119）。
   只换显示，不动 S 和 data-*，所以按钮的功能和保存的数据与语言无关。歌名、歌手、歌词、分类名这些用户的内容不换。 */
const UI = (() => {
  const D = window.HAMORU_V2 || {}, AT = ["placeholder", "title", "aria-label", "alt"], HAN = /[\u3400-\u9fff]/;
  const SKIP = "[translate=no],.lyric,.lyrics .ly,#hl,#hl2,div.fx,#lv,#lvf,#desk p,.hmcap,script,style,.code,pre";
  const ex = new Map(), pat = [], hit = new Map(), src = new WeakMap(), out = new WeakMap(), as = new WeakMap(); let lang = "zh", busy = false, own = new Set(), ownAt = 0;
  for (const [k, v] of Object.entries(D)) {
    if (!/\{\d\}/.test(k)) { ex.set(k, v); continue; }
    const o = [], n = k.replace(/\{\d\}/g, "").replace(/\s/g, "").length, any = n > 2 ? "([\\s\\S]*?)" : "([\\d.,:/ ]*?)";
    pat.push([n, new RegExp("^" + k.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{(\d)\}/g, (_, i) => { o.push(+i); return any; }) + "$"), v, o]);
  }
  pat.sort((a, b) => b[0] - a[0]);
  /* 用户自己的内容：和它完全一样的文字不翻译 */
  const mine = t => { if (typeof songs === "undefined") return false; const now = Date.now(); if (now - ownAt > 1000) { ownAt = now; own = new Set(S.cats || []); for (const s of songs) for (const x of [s.t, s.a, s.al]) if (x) own.add(x); for (const b of S.bl || []) if (b.note) own.add(b.note); ["演示音频（15 秒）", "未命名", "未分类"].forEach(x => own.delete(x)); } return own.has(t); };
  const core = (t, d) => {
    const i = lang === "ja" ? 0 : 1, e = ex.get(t); if (e) return e[i];
    for (const [, re, v, o] of pat) { const m = re.exec(t); if (m) return v[i].replace(/\{(\d)\}/g, (_, n) => { const x = m[o.indexOf(+n) + 1] ?? ""; return d < 3 ? part(x, d + 1) : x; }); }
    /* 「更改歌词：歌名」「播放 歌名」：前面是说明，后面是用户的内容 */
    const h = /^([^：]{1,14}：)([\s\S]+)$/.exec(t) || /^(播放|录|移除|选择|标为正在学|取消正在学|推荐|取消推荐|编辑|不公开|设为公开|试听我的录音)( [\s\S]+)$/.exec(t), hw = h && ex.get(h[1]); if (hw) return hw[i] + part(h[2], d + 1);
    if (t.includes("・")) { const l = t.split("・"), r = l.map(x => part(x, 3)); if (r.some((x, k) => x !== l[k])) return r.join(lang === "en" ? " · " : "・"); }
    return d < 2 ? join(t) : null;
  };
  /* 几个词直接拼成的文字（「高亮色 #fff」「今天 11:06」）：每个中文字都在对照表里时才拼着翻 */
  const join = t => { let r = "", i = 0; while (i < t.length) { if (!HAN.test(t[i])) { r += t[i++]; continue; } let n = Math.min(t.length - i, 16); while (n && !ex.has(t.substr(i, n))) n--; if (!n) return null; const w = ex.get(t.substr(i, n))[lang === "ja" ? 0 : 1], g = lang === "en" && /\w$/.test(r) && /^\w/.test(w); r += (g ? " " : "") + w; i += n; if (lang === "en" && /\w$/.test(w) && /\w/.test(t[i] || "")) r += " "; } return r; };
  const part = (t, d = 0) => {
    if (!t || !HAN.test(t)) return t; const [, a, c, z] = /^(\s*)([\s\S]*?)(\s*)$/.exec(t), k = c.replace(/\s+/g, " "); if (mine(k)) return t;
    let r = hit.get(k); if (r === undefined) { r = core(k, d); if (hit.size > 4000) hit.clear(); if (d < 3) hit.set(k, r); } return r === null ? t : a + r + z;
  };
  const tr = t => lang === "zh" ? t : part(String(t));
  const text = n => { const v = n.nodeValue; if (out.get(n) !== v) src.set(n, v); const r = tr(src.get(n)); out.set(n, r); if (r !== v) n.nodeValue = r; };
  const attrs = e => { let o = as.get(e); for (const a of AT) { const v = e.getAttribute(a); if (v === null) continue; if (!o) as.set(e, o = {}); if (o["_" + a] !== v) o[a] = v; const r = o["_" + a] = tr(o[a]); if (r !== v) e.setAttribute(a, r); } };
  const walk = r => {
    if (r.nodeType === 3) { if (!r.parentElement?.closest(SKIP)) text(r); return; } if (r.nodeType !== 1 || r.closest(SKIP)) return; attrs(r);
    const w = document.createTreeWalker(r, 5, n => n.nodeType === 1 && n.matches(SKIP) ? 2 : 1); let n; while (n = w.nextNode()) n.nodeType === 3 ? text(n) : attrs(n);
  };
  const mo = new MutationObserver(l => { if (busy) return; for (const r of l) { if (r.type === "childList") r.addedNodes.forEach(n => { if (n.isConnected) walk(n); }); else if (!r.target.isConnected) continue; else if (r.type === "characterData") { if (!r.target.parentElement?.closest(SKIP)) text(r.target); } else if (!r.target.closest(SKIP)) attrs(r.target); } mo.takeRecords(); });
  const set = l => {
    if (!["zh", "ja", "en"].includes(l)) l = "zh"; mo.disconnect(); lang = l; hit.clear(); document.documentElement.lang = l === "zh" ? "zh-CN" : l; walk(document.body);
    if (l !== "zh") mo.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: AT });
  };
  /* 默认的歌单名、介绍这类会变成用户内容的文字：还是默认时才跟着换 */
  const dflt = (now, zh) => [zh, ...(D[zh] || [])].includes(now) ? tr(zh) : now;
  return { get lang() { return lang; }, t: tr, set, dflt, guess: () => { const n = (navigator.language || "").toLowerCase(); return n.startsWith("zh") ? "zh" : n.startsWith("ja") ? "ja" : "en"; } };
})();
