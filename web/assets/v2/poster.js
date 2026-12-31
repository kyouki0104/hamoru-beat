/* 歌单分享图：1080×1920 的竖图，两种版式，可以放二维码，也可以存成 6 秒的动态视频（DEVLOG #120）。
   标题、介绍、放哪些歌、配色、背景图和「网页文件」共用，见 share.js。 */
Object.assign(S, { shM: "网页文件", pxL: "票根", pxS: true, pxG: "", pxU: "", pxA: true, pxN: true, pxD: 55 });
const PXF = `Inter,"Microsoft YaHei UI","Noto Sans JP","Meiryo",sans-serif`, PXT = 6;
let pxQ = null, pxQe = "", pxAv = null, pxBg = null, pxOn = 0, pxRec = null;
const pxImg = u => new Promise(ok => { if (!u) return ok(null); const m = new Image(); m.onload = () => ok(m); m.onerror = () => ok(null); m.src = u; });
const pxTags = () => { const own = S.pxG.split(/[、,，]/).map(x => x.trim()).filter(Boolean); return (own.length ? own : [...new Set(shList().flatMap(x => x[2]))]).slice(0, 4); };
const pxCut = (g, t, w) => { if (g.measureText(t).width <= w) return t; let a = [...t]; while (a.length && g.measureText(a.join("") + "…").width > w) a.pop(); return a.join("") + "…"; };
/* 按宽度折行。英文按词断开，中文和日文按字断开 */
const pxWrap = (g, t, w, max) => { const o = []; let l = ""; for (const p of t.match(/[\x21-\x7e]+\s*|[\s\S]/gu) || []) { if (l && g.measureText(l + p.trimEnd()).width > w) { o.push(l.trimEnd()); l = p; } else l += p; } if (l.trim()) o.push(l.trimEnd()); const r = o.slice(0, max); if (o.length > max) r[max - 1] = pxCut(g, r[max - 1] + "……", w); return r.map(x => pxCut(g, x, w)); };
const pxCover = (g, m, x, y, w, h) => { const k = Math.max(w / m.width, h / m.height); g.drawImage(m, x + (w - m.width * k) / 2, y + (h - m.height * k) / 2, m.width * k, m.height * k); };
const pxDraw = (g, t = 0) => {
  const W = 1080, H = 1920, c = SHC[S.shC], dark = c[5], ink = dark ? "#f7f3fa" : "#241a20", mist = dark ? "#c9c1d0" : "#665a62", card = dark ? "#1b1524" : "#ffffff", line = dark ? "#ffffff3a" : "#00000026", l = shList(), ph = t / PXT * Math.PI * 2;
  const font = (n, w = 400) => { g.font = `${w} ${n}px ${PXF}`; }, title = S.shT.trim() || S.bname, say = [SHB, UI.t(SHB)].includes(S.shB.trim()) ? "" : S.shB.trim(); /* 默认的介绍说的是网页里的按钮，图上不放 */
  const text = (s, x, y, col, al = "left") => { g.fillStyle = col; g.textAlign = al; g.fillText(s, x, y); };
  g.save(); g.textBaseline = "alphabetic"; g.fillStyle = c[0]; g.fillRect(0, 0, W, H);
  if (pxBg) { pxCover(g, pxBg, 0, 0, W, H); g.globalAlpha = S.pxD / 100; g.fillStyle = dark ? "#0b0812" : "#ffffff"; g.fillRect(0, 0, W, H); g.globalAlpha = 1; }
  else for (const [x, y, r, k, p] of [[180, 300, 820, 1, 0], [940, 1500, 900, 2, 2]]) { const a = x + Math.cos(ph + p) * 60, b = y + Math.sin(ph + p) * 60, q = g.createRadialGradient(a, b, 0, a, b, r); q.addColorStop(0, c[k] + (dark ? "cc" : "")); q.addColorStop(1, c[k] + "00"); g.fillStyle = q; g.fillRect(0, 0, W, H); }
  const av = (x, y, r) => { g.save(); g.beginPath(); g.arc(x, y, r, 0, 7); g.clip(); if (pxAv) pxCover(g, pxAv, x - r, y - r, r * 2, r * 2); else { g.fillStyle = c[4]; g.fillRect(x - r, y - r, r * 2, r * 2); font(r, 800); g.textBaseline = "middle"; text([...title][0] || "♪", x, y + r * .06, dark ? "#fff" : "#3a0f22", "center"); } g.restore(); };
  const chips = (y, x0, mid) => { font(32, 600); const T = pxTags().map(x => pxCut(g, x, 260)), ws = T.map(x => g.measureText(x).width + 52); while (ws.reduce((a, b) => a + b + 16, -16) > 780) { ws.pop(); T.pop(); } let x = mid ? W / 2 - ws.reduce((a, b) => a + b + 16, -16) / 2 : x0; T.forEach((v, i) => { g.beginPath(); g.roundRect(x, y, ws[i], 60, 30); g.strokeStyle = line; g.lineWidth = 2; g.stroke(); text(v, x + 26, y + 41, c[3]); x += ws[i] + 16; }); return T.length; };
  const qr = (x, y, s) => { g.fillStyle = "#fff"; g.beginPath(); g.roundRect(x, y, s, s, 22); g.fill(); const n = pxQ.length + 8, u = Math.floor(s / n), o = Math.floor((s - u * pxQ.length) / 2); g.fillStyle = "#000"; pxQ.forEach((r, j) => [...r].forEach((v, i) => { if (v === "1") g.fillRect(x + o + i * u, y + o + j * u, u, u); })); };
  const count = UI.t(`${l.length} 首歌`), guide = pxQ ? UI.t("扫码看歌单") : UI.t("想听哪首，告诉我歌名");
  if (S.pxL === "票根") {
    const X = 90, Y = 190, w = 900, h = 1500, cut = 1330, R = 34; g.save(); g.shadowColor = "#0006"; g.shadowBlur = 60; g.shadowOffsetY = 24; g.fillStyle = card; g.beginPath();
    g.moveTo(X + 48, Y); g.arcTo(X + w, Y, X + w, Y + 48, 48); g.lineTo(X + w, cut - R); g.arc(X + w, cut, R, -Math.PI / 2, Math.PI / 2, true); g.arcTo(X + w, Y + h, X + w - 48, Y + h, 48); g.arcTo(X, Y + h, X, Y + h - 48, 48); g.lineTo(X, cut + R); g.arc(X, cut, R, Math.PI / 2, -Math.PI / 2, true); g.arcTo(X, Y, X + 48, Y, 48); g.closePath(); g.fill(); g.restore();
    let y = Y + 110, x = X + 70; if (S.pxA) { av(x + 62, y + 32, 62); if (title !== S.bname) { font(36, 700); text(pxCut(g, S.bname, 560), x + 152, y + 46, ink); } y += 170; }
    font(78, 800); for (const v of pxWrap(g, title, w - 140, 2)) { text(v, x, y + 62, ink); y += 98; } y += 14;
    font(34); if (say) for (const v of pxWrap(g, say, w - 140, 2)) { text(v, x, y + 34, mist); y += 50; } y += 24;
    if (chips(y, x)) y += 96; if (S.pxN) { font(40, 700); text(count, x, y + 40, c[3]); y += 76; }
    if (S.pxS) { const n = Math.min(l.length, Math.max(0, Math.floor((cut - 60 - y) / 76))); for (let i = 0; i < n; i++) { const [a, b] = l[i]; font(36, 600); const tt = pxCut(g, a, 470); text(tt, x, y + 48, ink); font(30); text(pxCut(g, b, 240), X + w - 70, y + 48, mist, "right"); g.fillStyle = line; g.fillRect(x, y + 74, w - 140, 1); y += 76; } }
    g.strokeStyle = line; g.lineWidth = 4; g.setLineDash([14, 14]); g.beginPath(); g.moveTo(X + 60, cut); g.lineTo(X + w - 60, cut); g.stroke(); g.setLineDash([]);
    if (pxQ) { qr(X + 70, cut + 50, 260); font(48, 800); let q = cut + 160; for (const v of pxWrap(g, guide, 470, 2)) { text(v, X + 380, q, ink); q += 62; } } else { font(50, 800); let q = cut + 200; for (const v of pxWrap(g, guide, w - 140, 2)) { text(v, W / 2, q, ink, "center"); q += 64; } }
  } else {
    const y0 = 560, r = 390; g.save(); g.shadowColor = "#0008"; g.shadowBlur = 70; g.shadowOffsetY = 30; g.fillStyle = "#141218"; g.beginPath(); g.arc(W / 2, y0, r, 0, 7); g.fill(); g.restore(); g.lineWidth = 1.5; for (let k = 178; k < r - 8; k += 11) { g.strokeStyle = k % 3 ? "#ffffff14" : "#ffffff26"; g.beginPath(); g.arc(W / 2, y0, k, 0, 7); g.stroke(); }
    const s = g.createConicGradient(ph, W / 2, y0); for (const [p, a] of [[0, "00"], [.08, "38"], [.16, "00"], [.5, "00"], [.58, "38"], [.66, "00"], [1, "00"]]) s.addColorStop(p, "#ffffff" + a); g.fillStyle = s; g.beginPath(); g.arc(W / 2, y0, r, 0, 7); g.fill();
    if (S.pxA) { g.save(); g.translate(W / 2, y0); g.rotate(ph); g.translate(-W / 2, -y0); av(W / 2, y0, 165); g.restore(); } else { g.fillStyle = c[4]; g.beginPath(); g.arc(W / 2, y0, 165, 0, 7); g.fill(); g.fillStyle = c[0]; g.beginPath(); g.arc(W / 2, y0, 16, 0, 7); g.fill(); }
    let y = 1050; font(76, 800); for (const v of pxWrap(g, title, 900, 2)) { text(v, W / 2, y + 60, ink, "center"); y += 96; } font(34); if (say) for (const v of pxWrap(g, say, 860, 2)) { text(v, W / 2, y + 36, mist, "center"); y += 50; } y += 26;
    if (chips(y, 0, true)) y += 88; if (S.pxN) { font(40, 700); text(count, W / 2, y + 40, c[3], "center"); y += 70; }
    const end = pxQ ? 1510 : 1690; if (S.pxS) { const n = Math.min(l.length, Math.max(0, Math.floor((end - y) / 56))); font(34, 500); for (let i = 0; i < n; i++) { text(pxCut(g, l[i][1] ? `${l[i][0]} - ${l[i][1]}` : l[i][0], 820), W / 2, y + 42, ink, "center"); y += 56; } }
    if (pxQ) { qr(190, 1545, 240); font(46, 800); let q = 1650; for (const v of pxWrap(g, guide, 440, 2)) { text(v, 480, q, ink); q += 60; } } else { font(42, 700); text(pxCut(g, guide, 860), W / 2, 1770, ink, "center"); }
  }
  font(28); text(UI.t("用 Hamoru Beat 制作"), W / 2, 1866, mist, "center"); g.restore();
};
const pxLoad = async () => { [pxAv, pxBg] = await Promise.all([pxImg(S.shAv), pxImg(S.shImg)]); };
const pxPaint = () => { const v = $("#pxc"); if (v && !pxRec) pxDraw(v.getContext("2d"), pxOn); };
const pxLink = async () => { const u = S.pxU.trim(); pxQ = null; pxQe = ""; if (u) try { pxQ = (await api("/api/qr?text=" + encodeURIComponent(u))).rows; } catch (e) { pxQe = e.message; } if (u !== S.pxU.trim()) return; const n = $("#pxe"); if (n) n.textContent = pxNote(); pxPaint(); };
const pxNote = () => pxQe || (pxQ ? "扫码会打开这个地址，发出去前请自己扫一次" : "把导出的网页放到自己的网站后，填网址就会加上二维码；不填就不放");
const pxBody = sw => `<div class="shl"><div class="shp px"><canvas id="pxc" width="1080" height="1920" role="img" aria-label="分享图预览"></canvas></div><small id="pxi" aria-live="polite">1080 × 1920</small></div>
  <div class="shr"><div class="lrow"><b class="b13 grow">版式</b><div class="seg">${["票根", "黑胶"].map(v => `<button data-act="shPut" data-k="pxL" data-v="${v}" aria-pressed="${S.pxL === v}">${v}</button>`).join("")}</div></div>${shCommon()}
  ${S.shImg ? `<label>背景遮罩<input type="range" data-sh="pxD" min="0" max="90" value="${S.pxD}"></label>` : ""}<label>曲风标签<input class="field" data-sh="pxG" maxlength="60" value="${esc(S.pxG)}" placeholder="不填就用歌单里的分类，最多 4 个"></label><label>歌单网址（可不填）<input class="field" data-sh="pxU" maxlength="120" value="${esc(S.pxU)}" placeholder="https://" spellcheck="false"><small class="blk" id="pxe">${esc(pxNote())}</small></label>
  ${sw("pxS", "列出歌名", "放不下的不列出来")}${sw("pxN", "显示有多少首歌")}${sw("pxA", "显示头像")}</div>`;
const pxFoot = n => `<div class="row shb"><small class="grow">${n ? "" : "没有可以分享的歌"}</small>${pxRec ? B("pxStop", "取消导出", "line") : `${B("pxCopy", ic("copy") + "复制图片", "line")}${B("pxVid", ic("play") + "存成动态视频", "line")}${B("pxSave", ic("dl") + "保存图片", "pri")}`.replaceAll("<button", n ? "<button" : "<button disabled")}</div>`;
const pxBlob = () => new Promise((ok, no) => { const c = document.createElement("canvas"); c.width = 1080; c.height = 1920; pxDraw(c.getContext("2d"), 0); c.toBlob(b => b ? ok(b) : no(new Error("图片没有生成，请换一张背景再试")), "image/png"); });
/* 录 6 秒。窗口藏起来时画面会停，所以直接取消 */
const pxFilm = () => new Promise((ok, no) => {
  const type = ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"].find(t => window.MediaRecorder?.isTypeSupported(t)); if (!type) return no(new Error("这台电脑不能录制视频，请保存图片"));
  const c = document.createElement("canvas"), g = c.getContext("2d"), parts = []; c.width = 1080; c.height = 1920; pxDraw(g, 0); const st = c.captureStream(30), r = new MediaRecorder(st, { mimeType: type, videoBitsPerSecond: 8e6 }); let why = "", id = 0, t0 = 0;
  const stop = w => { why ||= w; cancelAnimationFrame(id); if (r.state !== "inactive") r.stop(); }, hid = () => { if (document.hidden) stop("窗口隐藏了，已取消导出"); }; pxRec = { stop: () => stop("已取消导出") }; document.addEventListener("visibilitychange", hid);
  r.ondataavailable = e => { if (e.data.size) parts.push(e.data); }; r.onerror = () => stop("视频导出失败，请保存图片"); r.onstop = () => { document.removeEventListener("visibilitychange", hid); st.getTracks().forEach(x => x.stop()); pxRec = null; why && why !== "ok" ? no(new Error(why)) : ok(new Blob(parts, { type: "video/webm" })); };
  const go = now => { t0 ||= now; const t = (now - t0) / 1000; if (t >= PXT) return stop("ok"); pxDraw(g, t); const v = $("#pxc"); if (v) v.getContext("2d").drawImage(c, 0, 0); else return stop("已取消导出"); const i = $("#pxi"); if (i) i.textContent = `正在导出 ${Math.round(t / PXT * 100)}%`; id = requestAnimationFrame(go); }; r.start(500); id = requestAnimationFrame(go);
});
Object.assign(A, {
  pxSave: wave(async () => { await pxLoad(); await shFile(shName() + ".png", await pxBlob()); }),
  pxCopy: wave(async () => { const b = pxBlob(); try { await navigator.clipboard.write([new ClipboardItem({ "image/png": b })]); } catch { throw Object.assign(new Error("复制不了，请用「保存图片」"), { api: 1 }); } toast("图片已复制，可以直接粘贴"); }),
  pxVid: wave(async () => { if (pxRec) return; try { await pxLoad(); const p = pxFilm(); shDlg(); const b = await p; if ($("#pxc")) shDlg(); await shFile(shName() + ".webm", b); } catch (e) { if ($("#pxc")) shDlg(); throw Object.assign(e, { api: 1 }); } }),
  pxStop: () => { pxRec?.stop(); return 1; },
});
