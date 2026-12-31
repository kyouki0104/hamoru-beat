/* 作者前端里只有桌面版才显示的部分：存储大项、更新弹窗、开机自启动、旧曲库恢复、安装日志、诊断结果、桌面歌词工具条。数据都是示例。 */
Object.assign(S, { boot: false, oldlib: 1, diagPath: "", sto: new Set(), stoOpen: new Set(["lib"]), stoMv: null, up: null });
const GB = v => v >= 1 ? v.toFixed(1) + " GB" : Math.round(v * 1024) + " MB";
/* 每项：编号、名字、说明、[小项：编号、名字、GB、说明、能清理、能换磁盘、位置] */
const STG = [["env", "运行环境", "分离歌曲需要的显卡和 CPU 组件。", [["env1", "NVIDIA 显卡环境", 5.2, "删除后要重新下载才能分离。", 1, 1, "D:\\Hamoru Beat\\.venv"]]],
  ["lib", "歌曲与曲库", "你的歌曲、分轨、封面和歌词。歌曲请在曲库里删除。", [["lib1", "曲库音频", 1.9, "这里不能勾选，避免误删。", 0, 1, "D:\\Hamoru Beat\\data\\songs"]]],
  ["mod", "分离模型", "下载的分离模型，可以换到空间更大的磁盘。", [["mod1", "必装模型（2 个）", 1.45, "删除后要重新下载才能分离。", 1, 1, "D:\\Hamoru Beat\\data\\models"]]],
  ["tmp", "临时文件与缓存", "没导出的结果也在这里，清理前先确认已经存好。", [["tmp1", "分离的临时文件", 1.2, "可以放心清理。", 1, 0, "D:\\Hamoru Beat\\data\\tmp"], ["tmp2", "歌词和封面缓存", .08, "清理后会重新读取。", 1, 0, "D:\\Hamoru Beat\\data\\cache"]]],
  ["pkg", "安装包与旧版本", "下载过的安装包和保留的旧版本。", [["pkg1", "更新安装包", .3, "可以放心清理。", 1, 0, "D:\\Hamoru Beat\\data\\updates"]]]];
const stAll = () => STG.flatMap(g => g[3]), stSum = a => a.reduce((n, x) => n + x[2], 0);
const stoV = () => { const big = STG.map(g => [...g, stSum(g[3])]).filter(g => g[4] > .1).sort((a, b) => b[4] - a[4]), sel = stAll().filter(x => S.sto.has(x[0]) && x[2]);
  return `<div class="card stack stg"><div class="row"><div class="grow"><h3>${ic("drive")}存储管理</h3><small>查看占用，选择清理，把大文件换到更合适的磁盘。</small></div>${B("say", ic("refresh") + "刷新", "txt gy", { v: "已重新统计" })}</div>
  <div class="two">${[["软件与专用数据", stSum(stAll())], ["临时文件与缓存", stSum(STG[3][3])]].map(([a, b]) => `<div class="box pad"><small>${a}</small><strong class="bigv">${GB(b)}</strong></div>`).join("")}</div><small>只列出合计超过 100 MB 的大项。展开后可以勾选清理，或把文件换到其他磁盘。</small>
  ${big.map(([k, n, d, l, v]) => { const o = S.stoOpen.has(k); return `<div class="sgc"><button class="sgh" data-act="stoT" data-k="${k}" aria-expanded="${o}"><span class="grow"><b>${n}</b><small>${d}</small></span><strong>${GB(v)}</strong>${ic(o ? "up" : "down")}</button>${o ? l.filter(x => x[2]).map(([i, t, s, w, c, m, p]) => `<div class="sgr"><input type="checkbox" data-sto="${i}" ${S.sto.has(i) ? "checked" : ""} ${c ? "" : "disabled"} aria-label="选择清理 ${t}"><div class="grow"><b>${t}</b><small>${GB(s)}</small><small>${w}</small><code class="cut" title="${p}">${p}</code></div>${I("say", "fopen", "打开位置：" + t, { v: "会打开文件夹" })}${m ? B("stoMove", ic("swap") + "换个磁盘", "line", { k: i }, "换个磁盘：" + t) : ""}</div>`).join("") : ""}</div>`; }).join("") || `<p class="empty">目前没有超过 100 MB 的大项</p>`}
  ${S.stoMv ? `<div class="box pad"><div class="row"><small class="grow">正在复制并校验「${S.stoMv[0]}」${S.stoMv[1]}%</small>${B("stoStop", "取消", "txt gy")}</div><div class="prog"><i style="width:${S.stoMv[1]}%"></i></div></div>` : ""}
  <div class="row topl"><div class="grow"><b>已选 ${sel.length} 项・${GB(stSum(sel))}</b><small class="blk">模型和环境需要自己勾选；曲库里的歌请到曲库删除。</small></div>${B("stoClr", ic("trash") + "清理所选", "line").replace("<button", sel.length ? "<button" : "<button disabled")}</div></div>`; };
const bootRow = () => `<div class="card slim3">${ROW(ic("power") + "开机自启动", "登录 Windows 后自动打开 Hamoru Beat。", SW("boot", "开机自启动"))}</div>`;
const diagRow = () => S.diagPath ? `<div class="row topl"><div class="grow"><b class="b13">诊断包已保存</b><small class="blk">${S.diagPath}</small></div>${B("say", ic("fopen") + "打开所在文件夹", "txt gy", { v: "会打开诊断包所在的文件夹" })}</div>` : "";
/* 曲库：导入文件夹、恢复旧曲库 */
const libTop = () => `<div class="row">${B("impDir", ic("fin") + "导入曲库文件夹", "line", {}, "扫描选中文件夹和里面的子文件夹")}${B("oldGo", ic("back0") + "恢复旧曲库", "line", {}, "选择旧版本的数据文件夹，找回歌曲、封面和歌词")}</div>`;
const libOld = () => S.oldlib ? `<div class="oldb"><span>${ic("back0")}</span><div class="grow"><b>发现旧版本的曲库数据</b><small>约 42 首歌・6 首手动改过的歌词・最后使用 2026/12/16</small><small class="cut">D:\\Hamoru Beat 旧版\\data（示例）</small></div>${B("oldGo", "一键恢复封面和歌词", "pri")}${B("oldNo", "不再提示", "line")}</div>` : "";
/* 更新弹窗 */
const upBox = () => { const u = S.up; dialog(`<div class="row nw upt"><span class="updi">${ic("dl")}</span><span class="grow"></span>${u.p >= 0 && u.p < 100 ? "" : I("upLater", "x", "下次再说")}</div><small class="kick">HAMORU BEAT・软件更新</small><h2>新版本 v2.1 ${u.p >= 100 ? "可以安装了" : "已准备好"}</h2><p class="mute">更新后继续使用你的曲库和个人设置。</p><div class="box pad upn">示例更新说明：桌面后台、单独的歌词窗口、系统快捷键。</div>
  ${u.p >= 0 ? `<div><small>${u.p >= 100 ? "校验通过，重启后完成安装。" : `正在下载 ${(u.p * .9).toFixed(1)} / 90.0 MB`}</small><div class="prog"><i style="width:${u.p}%"></i></div></div>` : ""}${u.p >= 100 && jOn() ? `<p class="hint">${ic("info")}还有歌曲正在分离，等做完再安装。</p>` : ""}
  <div class="row upf">${u.p < 0 ? B("upSkip", "跳过此版本", "line") + B("upLater", "下次再说", "line") + B("upGo", ic("dl") + "立即更新", "pri") : u.p < 100 ? B("upStop", "取消下载", "line") : B("upLater", "下次再说", "line") + B("upIns", ic("refresh") + "重启安装", "pri").replace("<button", jOn() ? "<button disabled" : "<button")}</div>`, 510); return 1; };
/* 桌面歌词工具条（没锁定时显示） */
const deskBar = () => `<b class="dkt"><i></i>Hamoru Beat 桌面歌词</b><span class="grow"></span>${I("dkFs", "min", "歌词缩小", { v: -2 })}<em>${S.dfs}</em>${I("dkFs", "add", "歌词放大", { v: 2 })}<select data-pick="dft" aria-label="桌面歌词字体">${Object.keys(FONTS).map(f => `<option ${S.dft === f ? "selected" : ""}>${f}</option>`).join("")}</select>${I("flip", "mic", (S.lead ? "关闭" : "打开") + "人声", { k: "lead" }, S.lead)}${I("flip", "one1", (S.inst ? "关闭" : "打开") + "伴奏", { k: "inst" }, S.inst)}${I("step", "prev", "上一首", { v: -1 })}${I("flip", S.play ? "pause" : "play", S.play ? "暂停" : "播放", { k: "play" })}${I("step", "next", "下一首", { v: 1 })}${I("flip", "unlock", "锁定位置，鼠标可以穿过歌词", { k: "lock" })}${I("flip", "x", "关闭桌面歌词", { k: "desk" })}`;
let stoT = 0, upT = 0;
Object.assign(A, {
  stoT: d => { S.stoOpen.has(d.k) ? S.stoOpen.delete(d.k) : S.stoOpen.add(d.k); }, stoClr: () => { const l = stAll().filter(x => S.sto.has(x[0]) && x[2]); ask("清理所选内容？", l.map(x => x[1]).join("、") + "会被删除。", "stoDo", {}, "清理"); return 1; },
  stoDo: () => { const l = stAll().filter(x => S.sto.has(x[0])), v = stSum(l); l.forEach(x => x[2] = 0); S.sto.clear(); shut(); toast(`清理完成，释放 ${GB(v)}（示例）`); },
  stoMove: d => { if (S.stoMv) return toast("先等这一项换完"), 1; S.stoMv = [stAll().find(x => x[0] === d.k)[1], 0]; clearInterval(stoT); stoT = setInterval(() => { if (!S.stoMv) return clearInterval(stoT); S.stoMv[1] += 5; if (S.stoMv[1] >= 100) { toast(`「${S.stoMv[0]}」已换到新的磁盘（示例）`); S.stoMv = null; clearInterval(stoT); } if (S.v === "set" && !$("#layer").innerHTML) render(); }, 250); }, stoStop: () => { S.stoMv = null; toast("已取消，继续用原来的位置"); },
  impDir: () => { S.itab = "raw"; return pickMany("", 1, f => { S.v = "imp"; iAdd(f); }); }, oldNo: () => { S.oldlib = 0; }, oldGo: () => { S.oldlib = 0; toast("已找回 42 首歌的封面和歌词（示例）"); },
  diagGo: () => { S.diagPath = "D:\\Hamoru Beat\\data\\诊断包（示例）.zip"; },
  chkUp: () => { S.up ||= { p: -1 }; return upBox(); }, upLater: () => { shut(); return 1; }, upSkip: () => { S.up = null; S.upd = "已跳过 v2.1，有更新的版本再提醒"; shut(); }, upIns: () => { shut(); toast("正式版会在这里重启并安装"); return 1; },
  upGo: () => { S.up.p = 0; clearInterval(upT); upT = setInterval(() => { if (!S.up || S.up.p < 0) return clearInterval(upT); S.up.p = Math.min(100, S.up.p + 5); if (S.up.p >= 100) clearInterval(upT); if ($("#layer .upt")) upBox(); }, 160); return upBox(); }, upStop: () => { S.up.p = -1; return upBox(); },
  logV: () => { dialog(`<div class="row nw"><h2 class="grow row">${ic("doc")}环境安装日志</h2>${I("shut", "x", "关闭安装日志")}</div><div class="row nw"><small class="grow">最近的安装记录</small>${I("say", "refresh", "刷新日志", { v: "已刷新" })}</div><pre class="logp" tabindex="0">21:12:03 检查显卡与驱动：示例显卡
21:12:05 下载运行环境 100%
21:14:40 校验压缩包：通过
21:15:58 解压并完成配置
21:16:02 环境已就绪</pre><div class="row"><code class="grow cut">D:\\Hamoru Beat\\data\\logs\\install.log</code>${B("logEnd", ic("down") + "最新日志", "txt gy")}${B("say", ic("doc") + "打开日志文件", "txt gy", { v: "会打开日志文件" })}</div>`, 730); return 1; }, logEnd: () => { const p = $(".logp"); p.scrollTop = p.scrollHeight; return 1; },
  dkFs: d => { S.dfs = Math.min(60, Math.max(14, S.dfs + +d.v)); }, edQuit: () => { S.ed = null; shut(); return 1; }, edBack: () => A.lyEdit({ id: S.ed.id }),
});
{ const x = A.edX; A.edX = () => { if (!S.ed?.dirty) return x(); dialog(`<h2>还有没保存的修改</h2><p class="mute">现在关掉，刚才改的歌词会丢掉。</p><div class="row upf">${B("edQuit", "放弃修改", "line")}${B("edBack", "继续编辑", "pri")}</div>`, 420); return 1; };
  ["edSort", "edNow", "edDel", "edAdd"].forEach(k => { const f = A[k]; A[k] = d => { S.ed.dirty = 1; return f(d); }; }); }
document.addEventListener("input", e => { if (e.target.dataset.ed && S.ed) S.ed.dirty = 1; });
document.addEventListener("change", e => { const t = e.target, d = t.dataset; if (d.sto) { t.checked ? S.sto.add(d.sto) : S.sto.delete(d.sto); render(); } if (d.pick) { S[d.pick] = t.value; render(); } });
/* 分类里挑歌、歌手改名、混音导出位置 */
Object.assign(S, { mixSafe: true, mixDir: "D:\\Hamoru Beat\\录音", cfq: "", cfs: new Set() });
const cfRows = () => playable().filter(s => (s.t + s.a).toLowerCase().includes(S.cfq.toLowerCase())).map(s => `<label class="cfr"><input type="checkbox" data-cf="${s.id}" ${S.cfs.has(s.id) ? "checked" : ""}>${cover(s)}<span class="grow"><b class="cut">${esc(s.t)}</b><small class="cut">${esc(s.a)}</small></span><small>${esc(s.cat || "未分类")}</small></label>`).join("") || `<p class="empty">没有找到这首歌</p>`;
Object.assign(A, {
  catFill: () => { S.cfq = ""; S.cfs = new Set(songs.filter(s => s.cat === S.cat).map(s => s.id)); dialog(`<div class="row nw"><div class="grow"><h2>添加歌曲到「${esc(S.cat)}」</h2><small>勾选要放进这个分类的歌；已经在别的分类里的歌会移过来。</small></div>${I("shut", "x", "关闭添加歌曲")}</div><input class="field" id="cfq" placeholder="搜歌名或歌手…" aria-label="搜歌名或歌手"><div class="cfl" id="cfl">${cfRows()}</div><div class="row upf">${B("shut", "取消", "line")}${B("cfDo", "保存", "pri")}</div>`, 520); return 1; },
  cfDo: () => { songs.forEach(s => { if (S.cfs.has(s.id)) s.cat = S.cat; else if (s.cat === S.cat) s.cat = ""; }); shut(); toast(`「${S.cat}」现在有 ${S.cfs.size} 首歌`); },
  bArtRen: () => { prompt2("重命名歌手", "bArtDo", S.bart, {}, "新歌手名"); return 1; }, bArtDo: () => { const v = $("#pv").value.trim(); if (!v) return toast("请输入歌手名"), 1; const l = songs.filter(s => s.a === S.bart); l.forEach(s => { s.t0 ||= [s.t, s.a]; s.a = v; }); S.bart = v; shut(); toast(`已更新 ${l.length} 首歌的歌手`); },
  mixDirPick: () => { toast("正式版会打开文件夹选择窗口"); return 1; },
});
document.addEventListener("input", e => { if (e.target.id === "cfq") { S.cfq = e.target.value; $("#cfl").innerHTML = cfRows(); } });
document.addEventListener("change", e => { const c = e.target.dataset.cf; if (c !== undefined) e.target.checked ? S.cfs.add(+c) : S.cfs.delete(+c); });
