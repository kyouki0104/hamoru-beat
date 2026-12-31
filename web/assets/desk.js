/* デスクトップ歌詞の窓。描き方は v2/fx.js で、設定画面のプレビューと同じもの（DEVLOG #116） */
(() => {
  const box = document.getElementById("desk"), bar = document.getElementById("bar"), sec = box.querySelector("section"), p = sec.firstElementChild;
  const svg = d => `<svg viewBox="0 0 24 24">${d}</svg>`;
  const BTN = [["min", "缩小", `<path d="M6 12h12"/>`], ["fs"], ["max", "放大", `<path d="M12 6v12M6 12h12"/>`], ["lead", "人声", `<rect x="9" y="4" width="6" height="10" rx="3"/><path d="M6 11a6 6 0 0 0 12 0M12 17v3"/>`], ["inst", "伴奏", `<path d="M9 17V6l10-2v11"/><circle cx="7" cy="17" r="2"/><circle cx="17" cy="15" r="2"/>`],
    ["prev", "上一首", `<path d="M18 6 9 12l9 6ZM6 6v12"/>`], ["play", "播放 / 暂停", ""], ["next", "下一首", `<path d="m6 6 9 6-9 6ZM18 6v12"/>`], ["lock", "锁定位置，鼠标可以穿过歌词", `<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>`], ["off", "关闭桌面歌词", `<path d="M6 6l12 12M18 6 6 18"/>`]];
  bar.innerHTML = BTN.map(([k, n, d]) => k === "fs" ? "<em></em>" : `<button data-k="${k}" title="${n}" aria-label="${n}">${svg(d)}</button>`).join("");
  const btn = k => bar.querySelector(`[data-k=${k}]`), send = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
  let html = "", line = "", fit = "", playing = null;
  const look = () => {
    box.className = `${S.lock ? "lock" : ""} ${S.dglow === "关闭" ? "shade" : ""}`;
    p.className = S.dlay === "竖排" ? "d8" : "";  sec.style.paddingTop = S.dlay === "动态文字" ? ".7em" : "";
    // 没锁定时多少留一点底色，看得出能抓住哪里；锁定后底色只在特意调深、或选了封面氛围时才留
    const bg = S.dbg; if (!S.lock) S.dbg = Math.max(20, bg); else if (S.dbgm === "透明") S.dbg = Math.max(0, bg - 40);
    box.style.background = deskBg(); S.dbg = bg;
    box.style.setProperty("--ad", S.dcol); box.style.fontFamily = `${FONTS[S.dft] || FONTS.微软雅黑},Inter,"Microsoft YaHei UI",sans-serif`;
    sec.style.justifyContent = { 左: "flex-start", 居中: "center", 右: "flex-end" }[S.dal]; p.style.textAlign = { 左: "left", 居中: "center", 右: "right" }[S.dal];
    p.style.textShadow = deskFx().textShadow; bar.querySelector("em").textContent = S.dfs; html = fit = "";
  };
  /* 一句太长时整体缩小，保证放得进窗口 */
  const size = () => { p.style.fontSize = S.dfs + "px"; const k = Math.min(1, (sec.clientWidth - 48) / p.offsetWidth, (sec.clientHeight - 2) / p.offsetHeight); if (k < 1) p.style.fontSize = Math.floor(S.dfs * k * .97 * 10) / 10 + "px"; };
  OV.set = m => { if (m.desk) look(); }; OV.song = () => { html = fit = ""; box.style.background && look(); };
  OV.draw = () => {
    const i = lineNow(), h = lyr.length ? deskHtml() : S.cur >= 0 ? esc([cur().t, cur().a].filter(Boolean).join(" ／ ")) || "♪" : "♪", f = S.cur + "|" + cur().tid + "|" + i + "|" + cur().cov;
    if (h !== html) p.innerHTML = html = h;
    if (f !== fit) { fit = f; size(); }
    const k = cur().tid + i; if (line && line !== k && DCUT[S.dcut] && !S.calm && S.dlay === "动态文字") p.animate(DCUT[S.dcut], { duration: 38000 / S.dspd, easing: "ease-out" }); line = k;
    if (playing !== S.play) { playing = S.play; btn("play").innerHTML = svg(playing ? `<path d="M9 6v12M15 6v12"/>` : `<path d="M8 5.500v13l10.500-6.500z"/>`); }
  };
  const act = { min: () => send("/api/desk", { size: Math.max(14, S.dfs - 2) }), max: () => send("/api/desk", { size: Math.min(60, S.dfs + 2) }), lock: () => send("/api/desk", { locked: true }), off: () => send("/api/desk", { on: false }) };
  const stems = async () => { try { const m = (await (await fetch("/api/player")).json()).prefs?.muted || {}; for (const k of ["lead", "inst"]) btn(k).setAttribute("aria-pressed", String(!m[k])); } catch {} };
  bar.addEventListener("mousedown", e => { if (e.target.closest("button")) e.stopPropagation(); });  // 按钮上不拖动窗口
  bar.onclick = async e => { const k = e.target.closest("button")?.dataset.k; if (!k) return; await (act[k] ? act[k]() : send("/api/background/act", { action: k })); setTimeout(stems, 250); };
  box.addEventListener("mouseenter", stems); addEventListener("resize", () => { fit = ""; });
  const lang = async () => { try { const l = (await (await fetch("/api/settings")).json()).ui_lang; if (l !== UI.lang) UI.set(l); } catch {} };
  box.addEventListener("mouseenter", lang); lang();
  look(); stems(); OV.go();
})();
