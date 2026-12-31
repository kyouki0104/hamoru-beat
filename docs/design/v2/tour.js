/* 首次打开时的引导：四步设置（set.js）之后，跟着真实页面走八步新手教程。数据都是示例。 */
Object.assign(S, { tour: -1, tRun: "", tP: 0, tDemo: -1, tMix: 0, tLib: 0, tKey: 0 });
const TOUR = ["打开本地分离，准备环境", "选择推理设备和原生预设", "一键准备必装模型", "选择导出文件夹", "分离一段 15 秒的演示音频", "试听并控制每条音轨", "认识曲库的三个按钮", "设置顺手的快捷键"];
const SEEN = "hamoru.v2.guide", seen = v => { try { return v ? localStorage.setItem(SEEN, v) : localStorage.getItem(SEEN); } catch { return null; } };
document.body.insertAdjacentHTML("beforeend", `<div id="spot" hidden></div><section id="coach" role="dialog" aria-label="新手教程" hidden></section>`);
const tBack = {}, TK = ["lead", "harm", "inst", "vlead", "vharm", "vinst", "simple", "mix", "vol"], tMods = () => S.mods.filter(m => m[3]);
const tHas = () => S.tDemo >= 0 && !songs[S.tDemo].gone, tMain = (a, t, d = {}, off = false) => B(a, t, "pri", d).replace("<button", off ? "<button disabled" : "<button");
const tTabs = (k, o) => `<div class="ttabs">${o.map((n, i) => `<button data-act="tSub" data-k="${k}" data-v="${i}" aria-pressed="${S[k] === i}">${i + 1}. ${n}</button>`).join("")}</div>`;
const tStat = (ok, t) => `<div class="tstat">${ic(ok ? "check" : "refresh")}<span>${t}</span></div>`;
const tOk = () => [S.v === "sep" && S.tEnv, S.smode === "原生预设流程", tMods().every(m => m[2]), !!S.sexp, S.tDemo >= 0 && !S.tRun, S.v === "play" && S.tMix >= 4, true, S.v === "set" && S.tKey >= 2][S.tour];
const tBody = () => [
  () => S.v !== "sep" ? `<p>先点左侧的「伴奏分离」。电脑上已经有环境就直接用，没有再下载。</p>${tMain("tGo", "打开伴奏分离", { v: "sep" })}`
    : `<p>分离歌曲需要一套运行环境，只要准备一次。</p>${tStat(S.tEnv, S.tEnv ? S.senv + "已就绪" : S.tRun === "env" ? "正在准备环境…" : "还没准备环境")}${S.tRun === "env" ? tBar() : S.tEnv ? "" : tMain("tEnv", ic("dl") + "下载并准备环境") + B("tEnvHave", ic("folder") + "选择已有的环境文件夹", "line")}`,
  () => `<p>推理设备保持「自动」就好。处理流程选「原生预设流程」，会把主唱、和声、伴奏分开。</p>${tStat(1, "检测到：示例显卡")}${tMain("tPre", ic("check") + "使用推荐设备和原生预设")}${S.smode === "原生预设流程" ? "<small>已选好：先分离人声和伴奏，再分离主唱与和声。</small>" : ""}`,
  () => `<p>用这两个模型就够了。已经有的会跳过，不会重复下载。</p><div class="tmods">${tMods().map(m => `<div><b>${m[0]}</b><small>${m[2] ? "已就绪" : S.tRun === "mod" ? "下载中" : "未下载"}</small></div>`).join("")}</div>${S.tRun === "mod" ? tBar() + B("tStop", "取消这次下载", "txt") : tMain("tMod", ic("dl") + (tOk() ? "必装模型已就绪" : "一键下载两个必装模型"), {}, tOk())}`,
  () => `<p>选一个文件夹，分离好的伴奏、和声、人声都会放在里面。</p><code class="cut">${esc(S.sexp || "还没选择导出文件夹")}</code>${tMain("tExp", ic("folder") + (S.sexp ? "更换导出文件夹" : "选择导出文件夹"))}<small>下一步会用一段 15 秒的演示音频真的分离一次，再放进曲库。</small>`,
  () => `<p>用刚才选好的环境和模型分离演示音频，完成后自动加入曲库。</p>${tStat(tOk(), tOk() ? "演示已分离，并加入曲库" : S.tRun === "demo" ? S.tP < 50 ? "正在分离人声和伴奏…" : "正在分离主唱与和声…" : "已取消")}${S.tRun === "demo" ? tBar() + B("tStop", "取消分离", "txt") : tOk() ? "" : tMain("tDemo", ic("refresh") + "重新分离演示")}<small>用多久要看你的显卡，音频不会上传。</small>`,
  () => S.v !== "play" ? `<p>打开刚才入库的演示音频，听听分离后的效果。</p>${tMain("tPlay", ic("play") + "打开演示音频的播放页")}`
    : `<p>${["", "在混音控制台关掉人声，就只剩伴奏与和声。", "再只留下人声，单独听主唱。", "每条音轨都能单独调；底栏的喇叭调总音量。", "开关和音量都试过了。可以继续自己玩，下一步会恢复原样。"][S.tMix]}</p>${tMain("tMixGo", ["", "演示：关闭人声", "演示：只听人声", "演示：调节音量", "恢复原来的音量"][S.tMix])}<small>也可以直接动高亮的那些开关。</small>`,
  () => `${tTabs("tLib", ["改歌词", "打开文件夹", "移除歌曲"])}<p>${["歌词按钮可以导入 LRC / TXT，也能直接改每句的时间。保存后播放页和桌面歌词会一起更新。", "文件夹按钮会打开这首歌的导出目录，方便找到分好的音轨。", "垃圾桶会先问你一次，确认后才移除歌曲和分轨。"][S.tLib]}</p>${S.v !== "lib" ? tMain("tGo", "打开曲库", { v: "lib" }) : tMain("tLibGo", ["打开演示歌曲的歌词编辑", "打开演示歌曲的文件夹", "看看移除前的确认"][S.tLib], {}, !tHas())}<small>${tHas() ? S.tLib === 2 ? "只打开确认窗口，删不删由你决定，取消就会保留。" : "这里只用演示歌曲，不会动你的其他歌。" : "演示歌曲已经移除，可以直接下一项。"}</small>`,
  () => S.v !== "set" || S.tab !== "快捷键" ? `<p>给播放、上一首、下一首和桌面歌词设好按键。</p>${tMain("tKeys", "打开快捷键设置")}`
    : `${tTabs("tKey", ["开关", "录制按键", "自动保存"])}<p>${["先打开「启用快捷键」。想在游戏或直播软件里也能用，再打开「启用后台全局快捷键」。", "点一下按键框，再按新的按键、组合键或鼠标侧键。Esc 取消。软件内和后台可以分开设。", "改完会马上保存。如果提示按键冲突，换一个组合就好。"][S.tKey]}</p>${S.tKey < 2 ? tMain("tSub", "了解下一项", { k: "tKey", v: S.tKey + 1 }) : ""}`,
][S.tour]();
const tBar = () => `<div class="prog"><i style="width:${S.tP}%"></i></div>`;
const tAim = () => { const nav = v => `#side [data-v="${v}"]`, open = $("#layer .dialog"); return open && S.tour === 6 ? open : $([
  S.v === "sep" ? "#g-env" : nav("sep"), S.v === "sep" ? "#g-flow" : nav("sep"), S.v === "sep" ? "#g-mod" : nav("sep"), S.v === "sep" ? "#g-exp" : nav("sep"), S.v === "sep" ? "#g-go" : nav("sep"),
  S.v === "play" ? ".mixp" : "#dock .np", S.v === "lib" ? `tr[data-i="${S.tDemo}"] .acts` : nav("lib"), S.v === "set" && S.tab === "快捷键" ? [".setp .two", ".setp [data-act=kRec]", ".setp .two"][S.tKey] : `#side [data-v="set"]`][S.tour]); };
let tHtml = "", tSeen = "";
function tourPlace() {
  const c = $("#coach"), s = $("#spot"), t = tAim(); if (S.tour < 0) return;
  const key = [S.tour, S.v, S.tKey, S.tLib].join(); if (t && key !== tSeen) { tSeen = key; t.scrollIntoView({ block: "center" }); }
  const r = t?.getBoundingClientRect(), vis = r && r.width && r.bottom > 0 && r.top < innerHeight; s.hidden = !vis; let b = null;
  if (vis) { const l = Math.max(6, r.left - 6), y = Math.max(6, r.top - 6); b = { l, y, r: Math.min(innerWidth - 6, r.right + 6), b: Math.min(innerHeight - 6, r.bottom + 6) }; Object.assign(s.style, { left: l + "px", top: y + "px", width: b.r - l + "px", height: b.b - y + "px" }); }
  const w = c.offsetWidth, h = c.offsetHeight, x2 = innerWidth - w - 20, y2 = innerHeight - h - 20, hit = ([x, y]) => b ? Math.max(0, Math.min(x + w, b.r) - Math.max(x, b.l)) * Math.max(0, Math.min(y + h, b.b) - Math.max(y, b.y)) : 0;
  const [x, y] = [[x2, y2], [x2, 84], [20, y2], [20, 84]].sort((m, n) => hit(m) - hit(n))[0]; Object.assign(c.style, { left: Math.max(12, x) + "px", top: Math.max(12, y) + "px" });
}
function tour() {
  const c = $("#coach"); c.hidden = S.tour < 0; if (S.tour < 0) { $("#spot").hidden = true; tHtml = ""; return; }
  const more = S.tour === 6 && S.tLib < 2;
  const h = `<div class="row"><small class="kick grow">新手教程・${S.tour + 1} / 8</small><small>${Math.round(S.tour / 8 * 100)}%</small></div><div class="prog"><i style="width:${S.tour / 8 * 100}%"></i></div><h2>${TOUR[S.tour]}</h2><div class="tbody">${tBody()}${S.tour > 0 && S.tour < 5 && S.v !== "sep" ? B("tGo", "返回伴奏分离", "line", { v: "sep" }) : ""}${$("#spot").hidden ? "<small>看不到高亮的位置时，切回对应页面或拉宽窗口。</small>" : ""}</div>
  <div class="row topl">${B("tPrev", "上一步", "txt").replace("<button", S.tour === 0 || S.tRun ? "<button disabled" : "<button")}<span class="grow"></span>${tMain("tNext", S.tour === 7 ? "完成教程" : more ? "下一项" : "下一步", {}, !tOk() || !!S.tRun)}</div>${B("tSkip", S.tRun ? "跳过教程，任务在后台继续" : "跳过教程", "txt")}`;
  if (h !== tHtml) { const a = c.contains(document.activeElement) ? document.activeElement.dataset.act : ""; c.innerHTML = tHtml = h; if (a) (c.querySelector(`[data-act="${a}"]:not(:disabled)`) || c.querySelector("button:not(:disabled)"))?.focus({ preventScroll: true }); }
  tourPlace();
}
const tSep = () => { S.v = "sep"; S.simple = false; };
const tEnd = () => { TK.forEach(k => S[k] = tBack[k]); tMods().forEach(m => m[2] = 1); S.sexp ||= tBack.sexp; S.tRun = ""; S.tour = -1; if (tHas() && S.cur === S.tDemo) S.play = false; };
const tStart = () => { TK.forEach(k => tBack[k] = S[k]); tBack.sexp = S.sexp; Object.assign(S, { tour: 0, tEnv: false, tRun: "", tP: 0, tDemo: -1, tMix: 0, tLib: 0, tKey: 0, sexp: "", smode: "单模型", v: "home", panel: "" }); tMods().forEach(m => m[2] = 0); tSeen = ""; };
const tAdd = () => { const old = songs.findIndex(s => s.demo && !s.gone); if (old >= 0) return S.tDemo = old; S.tDemo = songs.length; songs.push({ ...songs[0], id: S.tDemo, t: "演示音频（15 秒）", a: "Hamoru Beat", d: 15, n: 0, like: false, star: false, learn: false, cat: "", tags: [], demo: true }); ord.unshift(S.tDemo); };
const tOpen = () => { S.cur = S.tDemo; S.p = 0; S.play = true; S.v = "play"; S.mix = true; S.lead = S.harm = S.inst = true; S.tMix = 1; };
Object.assign(A, {
  gSkip: () => { S.gi = 0; seen("skipped"); shut(); toast("已跳过引导，可在设置中重新打开。"); return 1; },
  gGo: d => { S.gi += +d.v; if (S.gi > 3) { S.gi = 0; shut(); tStart(); return; } guide(); return 1; },
  tGo: d => { d.v === "sep" ? tSep() : (S.v = d.v); if (d.v === "lib") { S.cat = "全部歌曲"; S.filter = S.q = ""; } },
  tEnv: () => { S.tRun = "env"; S.tP = 0; }, tEnvHave: () => { S.tEnv = true; toast("会选择环境文件夹（示例）"); }, tPre: () => { S.sdev = "自动选择显卡（推荐）"; S.smode = "原生预设流程"; },
  tMod: () => { S.tRun = "mod"; S.tP = 0; }, tStop: () => { S.tRun = ""; S.tP = 0; }, tExp: () => { A.expPick(); }, tDemo: () => { S.tRun = "demo"; S.tP = 0; }, tPlay: () => tOpen(),
  tMixGo: () => { [0, () => { S.lead = false; }, () => { S.lead = true; S.harm = S.inst = false; }, () => { S.lead = S.harm = S.inst = true; S.vlead = 45; S.vinst = 90; S.vol = 70; }, () => { S.vlead = tBack.vlead; S.vinst = tBack.vinst; S.vol = tBack.vol; }][S.tMix](); S.tMix = Math.min(4, S.tMix + 1); },
  tSub: d => { shut(); S[d.k] = +d.v; }, tLibGo: () => { if (S.tLib === 0) A.lyEdit({ id: S.tDemo }); else if (S.tLib === 1) toast("会打开演示歌曲的文件夹"); else A.del1({ id: S.tDemo }); return 1; },
  tKeys: () => { S.v = "set"; S.tab = "快捷键"; S.q = ""; },
  tPrev: () => { shut(); S.tour--; if (S.tour < 5) tSep(); else if (S.tour === 5 && tHas()) tOpen(); else if (S.tour === 6) A.tGo({ v: "lib" }); },
  tNext: () => { shut(); if (S.tour === 6 && S.tLib < 2) { S.tLib++; return; } if (S.tour === 7) { tEnd(); seen("done"); S.v = "home"; toast("新手教程已完成，开始唱吧。"); return; }
    S.tour++; if (S.tour < 5) tSep(); if (S.tour === 4 && !tHas()) A.tDemo(); if (S.tour === 5) tOpen(); if (S.tour === 6) { ["vlead", "vharm", "vinst", "vol", "lead", "harm", "inst"].forEach(k => S[k] = tBack[k]); S.play = false; A.tGo({ v: "lib" }); } if (S.tour === 7) A.tKeys(); },
  tSkip: () => { shut(); tEnd(); seen("skipped"); toast("已跳过教程，可在设置中重新打开。"); },
});
P.push(tour);
setInterval(() => { if (S.tRun) { S.tP += S.tRun === "demo" ? 2 : 5; if (S.tP >= 100) { const k = S.tRun; S.tRun = ""; S.tP = 0; if (k === "env") S.tEnv = true; if (k === "mod") tMods().forEach(m => m[2] = 1); if (k === "demo") tAdd(); if (!$("#layer").innerHTML) return render(); } } if (S.tour >= 0) tour(); }, 150);
addEventListener("resize", tourPlace); addEventListener("scroll", () => S.tour >= 0 && tourPlace(), true);
if (!seen()) guide();   // 第一次打开时自动出现，跳过或做完后不再弹
