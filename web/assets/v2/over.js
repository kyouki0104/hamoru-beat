/* /live（OBS）和桌面歌词窗口共用：从 /ws/live 收歌词、位置和设置，填进 S 和当前歌曲，每帧交给 OV.draw 画。 */
const S = { cur: -1, p: 0, play: false, calm: matchMedia("(prefers-reduced-motion:reduce)").matches,
  dir: "h", lstyle: "neon", lbg: "透明", lft: "微软雅黑", lpos: "下", lal: "居中", lsz: 54, lhl: "#7cc8ff", ltx: "#e8f4ff", lsp: 100, lgl: 100, lx: 0, ly2: 0, lz: 1, lttl: true, lnx: true, ltr: true, limg: "",
  desk: true, lock: false, dfs: 32, dcol: "#ff9ec4", dlay: "双行", dal: "居中", dft: "微软雅黑", dbg: 40, dbgm: "透明", dglow: "关闭", dgeo: true, dpos: "自然错落", dmax: 4, dgap: 12, dtilt: 6, dwt: 750, dbig: 55, dspd: 100, ddim: 45, dcut: "缩小下落", dkeep: 8, dnx: true, dcal: true };
const OV = { draw: () => {}, set: () => {}, song: () => {}, st: { t: 0, playing: false, at: 0 } };
OV.lyrics = m => {
  const off = m.offset || 0, s = songs[0] = { id: 0, tid: m.track_id || "", t: m.title || "", a: m.artist || "", d: 1, ly: m.lines.length, cov: 0, rev: 0, off: -(OV.st.offset || 0) }, all = m.lines, f = all.filter(x => (x.text || "").trim());
  S.cur = 0; lyr.length = LT.length = LE.length = 0; s.ly = f.length;
  f.forEach(x => { const k = all.indexOf(x); lyr.push([esc(x.text), esc(x.translation || "")]); LT.push(x.time - off); LE.push((all[k + 1]?.time ?? x.time + 5) - off); });
  if (s.tid) { const im = new Image(); s.rev = Date.now(); im.onload = () => { s.cov = 1; }; im.src = `/api/tracks/${s.tid}/cover?v=${s.rev}`; if (S.dcal) voLoad(s.tid); }
  OV.song();
};
OV.state = m => { OV.st = { t: m.t, playing: m.playing, offset: m.offset || 0, rate: m.rate || 1, at: performance.now() }; if (songs[0]) songs[0].off = -OV.st.offset; S.play = m.playing; document.body.classList.toggle("playing", m.playing); };
OV.open = () => {
  const ws = new WebSocket(`ws://${location.host}/ws/live`);
  ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.desk || m.live) { if (m.desk) { deskIn(m.desk); if (S.dcal && songs[0]) voLoad(songs[0].tid); } OV.set(m); } else if (m.type === "lyrics") OV.lyrics(m); else if (m.type === "state") OV.state(m); };
  ws.onclose = () => setTimeout(OV.open, 1500);
};
/* 按播放时间自己往前走，网络或电脑卡一下也不会跳字 */
OV.loop = () => { S.p = OV.st.t + (OV.st.playing ? (performance.now() - OV.st.at) / 1000 * OV.st.rate : 0); OV.draw(); requestAnimationFrame(OV.loop); };
OV.go = () => { OV.open(); requestAnimationFrame(OV.loop); };
