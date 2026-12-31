/* 开机自启动、旧曲库恢复、诊断结果、桌面歌词工具条、分类里挑歌。存储和更新在 bind.js。 */
Object.assign(S, { boot: false, oldlib: null, diagPath: "", sto: new Set(), stoOpen: new Set(["library"]), stoMv: null, up: null });
const bootRow = () => `<div class="card slim3">${ROW(ic("power") + "开机自启动", "登录 Windows 后自动打开 Hamoru Beat。", SW("boot", "开机自启动"))}</div>`;
const diagRow = () => S.diagPath ? `<div class="row topl"><div class="grow"><b class="b13">诊断包已保存</b><small class="blk">${esc(S.diagPath)}</small></div>${B("reveal", ic("fopen") + "打开所在文件夹", "txt gy", { w: "path", p: S.diagDir })}</div>` : "";
/* 曲库：导入文件夹、恢复旧曲库 */
const libTop = () => `<div class="row">${B("impDir", ic("fin") + "导入曲库文件夹", "line", {}, "扫描选中文件夹和里面的子文件夹")}${B("oldGo", ic("back0") + "恢复旧曲库", "line", {}, "选择旧版本的数据文件夹，找回歌曲、封面和歌词")}</div>`;
/* 桌面歌词工具条（没锁定时显示） */
const deskBar = () => `<b class="dkt"><i></i>Hamoru Beat 桌面歌词</b><span class="grow"></span>${I("dkFs", "min", "歌词缩小", { v: -2 })}<em>${S.dfs}</em>${I("dkFs", "add", "歌词放大", { v: 2 })}<select data-pick="dft" aria-label="桌面歌词字体">${Object.keys(FONTS).map(f => `<option value="${f}" ${S.dft === f ? "selected" : ""}>${f}</option>`).join("")}</select>${I("flip", "mic", (S.lead ? "关闭" : "打开") + "人声", { k: "lead" }, S.lead)}${I("flip", "one1", (S.inst ? "关闭" : "打开") + "伴奏", { k: "inst" }, S.inst)}${I("step", "prev", "上一首", { v: -1 })}${I("flip", S.play ? "pause" : "play", S.play ? "暂停" : "播放", { k: "play" })}${I("step", "next", "下一首", { v: 1 })}${I("flip", "unlock", "锁定位置，鼠标可以穿过歌词", { k: "lock" })}${I("flip", "x", "关闭桌面歌词", { k: "desk" })}`;
Object.assign(A, {
  impDir: () => { S.itab = "raw"; return pickMany("", 1, f => { S.v = "imp"; iAdd(f); }); },
  dkFs: d => { S.dfs = Math.min(60, Math.max(14, S.dfs + +d.v)); }, edQuit: () => { S.ed = null; shut(); return 1; }, edBack: () => A.lyEdit({ id: S.ed.id }),
});
{ const x = A.edX; A.edX = () => { if (!S.ed?.dirty) return x(); dialog(`<h2>还有没保存的修改</h2><p class="mute">现在关掉，刚才改的歌词会丢掉。</p><div class="row upf">${B("edQuit", "放弃修改", "line")}${B("edBack", "继续编辑", "pri")}</div>`, 420); return 1; };
  ["edSort", "edNow", "edDel", "edAdd"].forEach(k => { const f = A[k]; A[k] = d => { S.ed.dirty = 1; return f(d); }; }); }
document.addEventListener("input", e => { if (e.target.dataset.ed && S.ed) S.ed.dirty = 1; });
document.addEventListener("change", e => { const t = e.target, d = t.dataset; if (d.sto) { t.checked ? S.sto.add(d.sto) : S.sto.delete(d.sto); render(); } if (d.pick) { S[d.pick] = t.value; render(); } });
/* 分类里挑歌、歌手改名、混音导出位置 */
Object.assign(S, { mixSafe: true, mixDir: "", cfq: "", cfs: new Set() });
const cfRows = () => playable().filter(s => (s.t + s.a).toLowerCase().includes(S.cfq.toLowerCase())).map(s => `<label class="cfr"><input type="checkbox" data-cf="${s.id}" ${S.cfs.has(s.id) ? "checked" : ""}>${cover(s)}<span class="grow"><b class="cut">${esc(s.t)}</b><small class="cut">${esc(s.a)}</small></span><small>${esc(s.cat || "未分类")}</small></label>`).join("") || `<p class="empty">没有找到这首歌</p>`;
Object.assign(A, {
  catFill: () => { S.cfq = ""; S.cfs = new Set(songs.filter(s => s.cat === S.cat).map(s => s.id)); dialog(`<div class="row nw"><div class="grow"><h2>添加歌曲到「${esc(S.cat)}」</h2><small>勾选要放进这个分类的歌；已经在别的分类里的歌会移过来。</small></div>${I("shut", "x", "关闭添加歌曲")}</div><input class="field" id="cfq" placeholder="搜歌名或歌手…" aria-label="搜歌名或歌手"><div class="cfl" id="cfl">${cfRows()}</div><div class="row upf">${B("shut", "取消", "line")}${B("cfDo", "保存", "pri")}</div>`, 520); return 1; },
  cfDo: () => { songs.forEach(s => { if (S.cfs.has(s.id)) s.cat = S.cat; else if (s.cat === S.cat) s.cat = ""; }); shut(); toast(`「${S.cat}」现在有 ${S.cfs.size} 首歌`); },
  bArtRen: () => { prompt2("重命名歌手", "bArtDo", S.bart, {}, "新歌手名"); return 1; }, bArtDo: () => { const v = $("#pv").value.trim(); if (!v) return toast("请输入歌手名"), 1; const l = songs.filter(s => artsOf(s.a).includes(S.bart)); l.forEach(s => { s.t0 ||= [s.t, s.a]; s.a = s.a.split(new RegExp(`(${ARTX.source})`)).map(x => x.trim() === S.bart ? v : x).join(""); }); S.bart = v; shut(); toast(`已更新 ${l.length} 首歌的歌手`); },
});
document.addEventListener("input", e => { if (e.target.id === "cfq") { S.cfq = e.target.value; $("#cfl").innerHTML = cfRows(); } });
document.addEventListener("change", e => { const c = e.target.dataset.cf; if (c !== undefined) e.target.checked ? S.cfs.add(+c) : S.cfs.delete(+c); });
