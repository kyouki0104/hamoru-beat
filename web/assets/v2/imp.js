/* 导入音频：歌曲文件（整首）、已经分好的分轨。一次可以放很多首。 */
Object.assign(S, { itab: "raw", irun: true, icat: "未分类", iraw: [], ims: [{ t: "", a: "", f: {} }] });
const ISLOT = [["伴奏", "必需", "one1"], ["人声", "可以不放", "mic"], ["和声", "可以不放", "note"], ["歌词", "不放会自动找", "doc"], ["封面", "不放会自动找", "imgadd"]];
const iAud = n => /\.(flac|wav|mp3|m4a|aac|ogg|aiff?)$/i.test(n), iLrc = n => /\.(lrc|txt)$/i.test(n), iImg = n => /\.(png|jpe?g|webp)$/i.test(n);
const iRole = n => iLrc(n) ? "歌词" : iImg(n) ? "封面" : /带和声|ハモリ入り|with.harmony/i.test(n) ? "伴奏" : /和声|harm|back(ing)?.?voc|ハモリ/i.test(n) ? "和声" : /伴奏|inst|backing|karaoke|off.?vocal|minus/i.test(n) ? "伴奏" : /人声|主唱|ボーカル|メイン|vocal|vox|[_\- ]lead\b/i.test(n) ? "人声" : "";
const iBase = n => n.replace(/\.[^.]+$/, "").replace(/[\s_\-（(\[]*(带和声伴奏|ハモリ入りの伴奏|backing with harmony|和声|伴奏|人声|主唱|メインボーカル|メイン|ボーカル|ハモリ|lead|backing|harmony|instrumental|inst|karaoke|vocals?|vox|cover|封面|歌词)[)）\]]*$/i, "").trim();
const iOk = m => m.t.trim() && m.f.伴奏, iEmpty = m => !m.t && !m.a && !Object.keys(m.f).length;
const pickMany = (accept, dir, cb) => { const f = document.createElement("input"); f.type = "file"; f.multiple = true; if (dir) f.webkitdirectory = true; else f.accept = accept; f.onchange = () => { if (f.files.length) { cb([...f.files]); render(); } }; f.click(); return 1; };
const iAdd = fs => { let skip = 0;
  if (S.itab === "raw") fs.forEach(f => iAud(f.name) ? S.iraw.push([f.name, f.size > 1e5 ? (f.size / 1048576).toFixed(1) + " MB" : Math.ceil(f.size / 1024) + " KB", f]) : skip++);
  else fs.forEach(f => { const r = iRole(f.name) || (iAud(f.name) ? "伴奏" : ""), b = iBase(f.name); if (!r) return skip++; let m = S.ims.find(x => x.k === b || x.t === b); if (!m && ["歌词", "封面"].includes(r) && S.ims.length === 1 && !iEmpty(S.ims[0])) m = S.ims[0]; if (!m) { S.ims = S.ims.filter(x => !iEmpty(x)); const p = b.split(/\s+-\s+/); m = { k: b, t: p[1] || p[0], a: p[1] ? p[0] : "", f: {} }; S.ims.push(m); } if (m.f[r]) skip++; else m.f[r] = f; });
  toast(skip ? `有 ${skip} 个文件用不上，没有放入` : `已放入 ${fs.length} 个文件`); };
const iDrop = (t, d) => `<div class="drop idrop" data-act="iPick" role="button" tabindex="0">${ic("tray")}<b>${t}</b><small>${d}</small><div class="row">${B("iPick", ic("add") + "选择文件（可多选）", "line")}${B("iPick", ic("folder") + "选择文件夹", "line", { dir: 1 })}</div></div>`;
const iFoot = (n, t, note) => `<div class="row ifoot"><small class="grow">${note}</small><span class="row nw"><small>放进</small>${SEL("icat", ["未分类", ...S.cats], "导入到分类")}</span><button class="btn pri" data-act="iGo" ${n && !S.ibusy ? "" : "disabled"}>${ic("tray")}${t}</button></div>`;
const iRaw = () => `<section class="card stack">${iDrop("把歌曲拖到这里", "FLAC、WAV、MP3、M4A、OGG 都可以，原文件不会改动")}
  ${S.iraw.length ? `<div class="ilist">${S.iraw.map(([n, z], i) => `<div class="iraw"><span class="iic">${ic("one1")}</span><div class="grow"><b class="cut">${esc(n)}</b><small>${z}</small></div>${I("iDel", "x", "移除 " + n, { i })}</div>`).join("")}</div>` : ""}
  <div class="inl set1">${ROW("导入后接着分离伴奏和人声", S.irun ? "会排进「伴奏分离」的队列，用那里的设置" : "只放进曲库，以后随时可以再分离", SW("irun", "导入后接着分离伴奏和人声"))}</div>${iFoot(S.iraw.length, S.irun ? `导入并分离 ${S.iraw.length} 首` : `导入 ${S.iraw.length} 首`, S.iraw.length ? `共 ${S.iraw.length} 首` : "还没有放入歌曲")}</section>`;
const iStem = () => { const n = S.ims.filter(iOk).length, bad = S.ims.filter(m => !iEmpty(m) && !iOk(m)).length;
  return `<section class="card stack">${iDrop("把分好的文件一起拖到这里", "可以一次放很多首，会按文件名认出是哪首歌的伴奏、人声、和声、歌词和封面")}
  ${S.ims.map((m, i) => `<div class="ims"><div class="row nw"><input class="field grow" id="im-t${i}" data-im="t" data-i="${i}" value="${esc(m.t)}" placeholder="歌名（必填）" aria-label="第 ${i + 1} 首的歌名"><input class="field grow" id="im-a${i}" data-im="a" data-i="${i}" value="${esc(m.a)}" placeholder="歌手" aria-label="第 ${i + 1} 首的歌手">${I("iRm", "trash", "移除这一首", { i })}</div>
  <div class="islots">${ISLOT.map(([k, d, c]) => `<div class="isl ${m.f[k] ? "has" : ""}"><button data-act="iSlot" data-i="${i}" data-k="${k}" title="${m.f[k] ? esc(m.f[k].name) : `选择${k}文件`}">${ic(m.f[k] ? "ok" : c)}<span><b>${k}</b><small class="cut">${esc(m.f[k]?.name || d)}</small></span></button>${m.f[k] ? I("iClr", "x", "拿掉" + k, { i, k }) : ""}</div>`).join("")}</div></div>`).join("")}
  <div>${B("iNew", ic("add") + "手动加一首", "line")}</div>${iFoot(n, `导入 ${n} 首`, bad ? `有 ${bad} 首还缺歌名或伴奏` : n ? "歌词支持 UTF-8、GBK 和 Shift_JIS" : "只有歌名和伴奏是必需的")}</section>`; };
V.imp = () => `<div class="page libp impp"><h1>导入音频</h1><p class="mute">把电脑里的歌放进曲库。全部在本机处理，不上传到网上。</p>
  <div class="tabs">${[["raw", "歌曲文件", "one1"], ["stem", "已经分好的分轨", "slid"]].map(([k, n, i]) => `<button data-act="put" data-k="itab" data-v="${k}" aria-pressed="${S.itab === k}">${ic(i)} ${n}</button>`).join("")}</div>${S.itab === "raw" ? iRaw() : iStem()}</div>`;
Object.assign(A, {
  iPick: d => pickMany(S.itab === "raw" ? "audio/*,.flac,.m4a,.ogg" : "audio/*,.flac,.m4a,.ogg,.lrc,.txt,image/*", d.dir, iAdd), iDel: d => { S.iraw.splice(+d.i, 1); }, iRm: d => { S.ims.splice(+d.i, 1); if (!S.ims.length) S.ims.push({ t: "", a: "", f: {} }); }, iNew: () => { S.ims.push({ t: "", a: "", f: {} }); }, iClr: d => { delete S.ims[d.i].f[d.k]; },
  iSlot: d => file(d.k === "歌词" ? ".lrc,.txt" : d.k === "封面" ? "image/*" : "audio/*,.flac,.m4a,.ogg", (_, f) => { const m = S.ims[d.i]; m.f[d.k] = f; if (!m.t && d.k !== "封面") m.t = iBase(f.name); }),

});
document.addEventListener("input", e => { const d = e.target.dataset; if (d.im) { S.ims[d.i][d.im] = e.target.value; const n = S.ims.filter(iOk).length, b = $(".ifoot .pri"); if (b) { b.disabled = !n; b.innerHTML = ic("tray") + `导入 ${n} 首`; } } });
document.addEventListener("keydown", e => { if (e.target.classList?.contains("idrop") && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); A.iPick({}); } });
