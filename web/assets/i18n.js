// 画面の言語を切り替える（v1.4・DEVLOG #67）
// 画面に出た日本語を、i18n-dict.js の対応表で中文・English に置き換える。
// 曲名・歌詞・ファイル名など、ユーザーの内容は置き換えない（SKIP）。
(() => {
  const LANGS = { ja: -1, zh: 0, en: 1 };
  const DICT = window.HAMORU_DICT || {};
  const SKIP = [".ly-scroll", ".pl-title", ".card-title", ".t-title b", ".mt-info b", ".mt-info em", ".mt-pre", ".te-tx",
    "textarea", ".rp-env", "[translate=no]", ".lyric", ".lv-line", ".pl-tab i", "script", "style"].join(",");
  const ATTRS = ["placeholder", "title", "aria-label"];
  let lang = "ja";
  try { lang = localStorage.getItem("hamoru.lang") || "ja"; } catch {}
  if (!(lang in LANGS)) lang = "ja";

  const exact = new Map();
  const patterns = [];
  const esc = s => s.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
  for (const [k, v] of Object.entries(DICT)) {
    if (!v || !v[0]) continue;
    if (/\{\d\}/.test(k)) {
      const order = [];
      const re = new RegExp("^" + esc(k).replace(/\\?\{(\d)\\?\}/g, (_, n) => { order.push(Number(n)); return "(.+?)"; }) + "$", "s");
      patterns.push({ re, order, v });
    } else exact.set(k.replace(/\s+/g, " ").trim(), v);
  }
  // 長い（具体的な）型から先に試す
  patterns.sort((a, b) => b.re.source.length - a.re.source.length);

  function tr(text) {
    if (lang === "ja" || !text) return null;
    const i = LANGS[lang];
    const m = text.match(/^(\s*)([\s\S]*?)(\s*)$/);
    const core = m[2].replace(/\s+/g, " ");
    if (!core || !/[ぁ-んァ-ヶ一-龥々ー]/.test(core)) return null;
    let out = exact.get(core)?.[i];
    if (out == null) {
      for (const p of patterns) {
        const mm = core.match(p.re);
        if (!mm) continue;
        out = p.v[i].replace(/\{(\d)\}/g, (_, n) => { const val = mm[p.order.indexOf(Number(n)) + 1] ?? ""; return exact.get(val)?.[i] ?? val; });
        break;
      }
    }
    if (out == null && core.includes("・ ")) {  // 「遊星 ・ ハモリ残し」のように区切られた文字は、わかる部分だけ置き換える
      const parts = core.split(/(\s*・\s+)/);
      const t = parts.map(x => exact.get(x.trim())?.[i] ?? x);
      if (t.some((x, k) => x !== parts[k])) out = t.join("");
    }
    return out == null ? null : m[1] + out + m[3];
  }

  const orig = new WeakMap();      // 文字のノード → もとの日本語
  const last = new WeakMap();      // 文字のノード → こちらで入れた訳
  const attrOrig = new WeakMap();  // 要素 → {属性: もとの日本語}
  let busy = false;

  function doText(n) {
    const v = n.nodeValue;
    if (last.get(n) !== v) orig.set(n, v);  // アプリ側が書き換えた → それが新しいもとの文
    const src = orig.get(n);
    const out = tr(src) ?? src;
    if (out !== v) { last.set(n, out); n.nodeValue = out; } else last.set(n, v);
  }
  function doAttrs(el) {
    let o = attrOrig.get(el);
    for (const a of ATTRS) {
      if (!el.hasAttribute(a)) continue;
      const v = el.getAttribute(a);
      if (!o) { o = {}; attrOrig.set(el, o); }
      if (o["_" + a] !== v) o[a] = v;
      const out = tr(o[a]) ?? o[a];
      o["_" + a] = out;
      if (out !== v) el.setAttribute(a, out);
    }
  }
  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { if (!root.parentElement?.closest(SKIP)) doText(root); return; }
    if (root.nodeType !== 1 || root.closest?.(SKIP)) return;
    doAttrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode: n => (n.nodeType === 1 && n.matches(SKIP)) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    let n;
    while ((n = w.nextNode())) n.nodeType === 3 ? doText(n) : doAttrs(n);
  }
  function apply() {
    busy = true;
    try {
      walk(document.body);
      if (!document.__titleOrig) document.__titleOrig = document.title;
      document.title = tr(document.__titleOrig) ?? document.__titleOrig;
    } finally { busy = false; }
  }
  const mo = new MutationObserver(list => {
    if (busy) return;
    busy = true;
    try {
      for (const r of list) {
        if (r.type === "characterData") { if (!r.target.parentElement?.closest(SKIP)) doText(r.target); }
        else if (r.type === "attributes") { if (!r.target.closest(SKIP)) doAttrs(r.target); }
        else r.addedNodes.forEach(walk);
      }
    } finally { busy = false; }
  });
  const nativeConfirm = window.confirm.bind(window);
  window.confirm = msg => nativeConfirm(tr(String(msg)) ?? msg);

  window.HamoruI18n = {
    get lang() { return lang; },
    t: s => tr(s) ?? s,
    setLang(l) {
      if (!(l in LANGS)) return;
      lang = l;
      try { localStorage.setItem("hamoru.lang", l); } catch {}
      document.documentElement.lang = l === "zh" ? "zh-CN" : l;
      apply();
    },
  };
  document.documentElement.lang = lang === "zh" ? "zh-CN" : lang;
  const start = () => { apply(); mo.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS }); };
  if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
})();
