/* 配信用の歌詞（OBS のブラウザソース・/live）。描き方は v2/fx.js で、アプリのプレビューと同じもの（DEVLOG #116） */
(() => {
  const q = new URLSearchParams(location.search), st = document.getElementById("st"), lv = document.getElementById("lv"), bc = st.firstElementChild;
  // URL に書いた見た目で固定する（/live?style=bar&font_size=60 など）。書いていないものは設定に従う
  const fixed = {};
  for (const [k, v] of q) {
    if (["style", "orientation", "bg", "font", "pos", "align"].includes(k) && /^[a-z0-9]*$/.test(v)) fixed[k] = v;
    else if (["font_size", "speed", "glow", "x", "y", "zoom"].includes(k) && v !== "" && isFinite(v)) fixed[k] = Number(v);
    else if ((k === "primary" || k === "accent") && /^#[0-9a-f]{6}$/i.test(v)) fixed[k] = v;
    else if (["show_translation", "show_title", "show_next"].includes(k)) fixed[k] = v === "1" || v === "true";
  }
  let set = {}, html = "", art = "";
  const look = () => {
    st.className = `lpv ${S.dir} lb${Math.max(0, LBG.indexOf(S.lbg))}`;
    st.style.backgroundImage = S.lbg === "自选图片" && S.limg ? `url(${S.limg})` : "";
    lv.className = `p${Math.max(0, "上中下".indexOf(S.lpos))} a${Math.max(0, ["左", "居中", "右"].indexOf(S.lal))}`;
    const c = { "--sz": Math.min(innerWidth, innerHeight) * S.lsz / 1080 + "px", "--hl": S.lhl, "--tx": S.ltx, "--gl": S.lgl / 100, "--sp": 100 / S.lsp };
    for (const k in c) lv.style.setProperty(k, c[k]);
    lv.style.fontFamily = `${LFN[S.lft] || LFN.微软雅黑},Inter,"Microsoft YaHei UI",sans-serif`;
    lv.style.transform = `translate(${S.lx}%,${S.ly2}%) scale(${S.lz})`;
    html = art = "";
  };
  OV.set = m => { if (!m.live) return; set = { ...set, ...m.live, ...fixed }; liveIn(set); look(); };
  OV.draw = () => {
    if (S.redo) { S.redo = 0; look(); }
    const h = lvHtml(); if (h !== html) lv.innerHTML = html = h;
    if (h) fxOn(lv, lineK(lineNow()));
    const c = S.lbg === "封面虚化" && S.cur >= 0 ? cover(cur()) : ""; if (c !== art) { bc.innerHTML = art = c; bc.hidden = !c; }
  };
  addEventListener("resize", look);
  look(); OV.go();
  // プレビュー（?preview）：流れている曲がないときだけ、見本を動かす
  if (q.has("preview")) setTimeout(() => { if (songs[0]) return; OV.lyrics({ title: "見本の曲", artist: "Hamoru", lines: [{ time: 0, text: "歌詞がここに流れます", translation: "歌词会显示在这里" }, { time: 3.2, text: "歌うところから色が変わる", translation: "唱到哪里，颜色就变到哪里" }, { time: 6.4, text: "次の行も続きます", translation: "下一句也会跟上" }] }); const tick = () => { if (!songs[0].tid) { OV.state({ t: 0, playing: true }); setTimeout(tick, 9600); } }; tick(); }, 800);
})();
