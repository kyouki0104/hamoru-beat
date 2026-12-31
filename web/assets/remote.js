// スマホのリモコン（v2.5・DEVLOG #98）
(function () {
  const $ = id => document.getElementById(id);
  const TEXT = {
    zh: { pair: "输入电脑上显示的 6 位配对码", go: "配对", bad: "配对码不对，请看电脑上最新的配对码", wait: "试得太多次了，请等半分钟再试", lost: "连不上电脑", none: "还没有选歌", lead: "人声", backing: "和声", inst: "伴奏", vol: "音量", queue: "接下来唱", prev: "上一首", next: "下一首", play: "播放或暂停", rec: "正在录音，不能换歌", no: "没有歌词" },
    ja: { pair: "PC に出ている 6 けたの番号を入れてください", go: "つなぐ", bad: "番号が違います。PC の新しい番号を見てください", wait: "間違いが続いたため、30 秒ほど待ってください", lost: "PC につながりません", none: "曲が選ばれていません", lead: "メイン", backing: "ハモリ", inst: "伴奏", vol: "音量", queue: "次に歌う", prev: "前の曲", next: "次の曲", play: "再生・一時停止", rec: "録音中は曲を替えられません", no: "歌詞がありません" },
    en: { pair: "Enter the 6-digit code shown on the PC", go: "Pair", bad: "Wrong code. Check the latest code on the PC", wait: "Too many tries. Wait 30 seconds", lost: "Can't reach the PC", none: "No song selected", lead: "Vocal", backing: "Harmony", inst: "Backing", vol: "Volume", queue: "Up next", prev: "Previous", next: "Next", play: "Play or pause", rec: "Recording: can't change songs", no: "No lyrics" },
  };
  let T = TEXT.zh, st = null, at = 0, L = null, line = -2, cover = null, sliding = 0;
  let token = ""; try { token = localStorage.getItem("hamoru.remote") || ""; } catch {}
  const keep = t => { token = t; try { t ? localStorage.setItem("hamoru.remote", t) : localStorage.removeItem("hamoru.remote"); } catch {} };

  async function api(path, body) {
    const r = await fetch(path, { method: body ? "POST" : "GET", body: body && JSON.stringify(body),
      headers: { ...(body && { "Content-Type": "application/json" }), ...(token && { Authorization: "Bearer " + token }) } });
    if (r.status === 401) { keep(""); show(); }
    if (!r.ok) throw Object.assign(new Error(), { status: r.status });
    return r;
  }
  const show = () => { $("pair").hidden = !!token; $("app").hidden = !token; };
  async function pair(code) {
    $("pe").textContent = "";
    try {
      const name = /iPhone|iPad|Android/.exec(navigator.userAgent)?.[0] || "Phone";
      keep((await (await api("/pair", { code, name })).json()).token); show(); poll(true);
    } catch (e) { $("pe").textContent = e.status === 429 ? T.wait : e.status === 403 ? T.bad : T.lost; $("code").value = ""; }
  }
  $("pair").onsubmit = e => { e.preventDefault(); pair($("code").value); };

  async function take(s) {
    const changed = !st || s.track_id !== st.track_id;
    st = s; at = performance.now();
    $("ti").textContent = s.title || T.none; $("ar").textContent = s.artist || "";
    $("pi").setAttribute("d", s.playing ? "M7 4h3v16H7zM14 4h3v16h-3z" : "M7 4l13 8-13 8z");
    for (const b of document.querySelectorAll(".st button")) { b.hidden = !s.stems.includes(b.dataset.a); b.setAttribute("aria-pressed", String(!s.muted[b.dataset.a])); }
    $("vb").hidden = !s.can_volume;
    if (performance.now() - sliding > 1000) $("vo").value = Math.round(s.volume * 100);
    $("qb").hidden = !s.queue.length; $("qt").textContent = `${T.queue} (${s.queue.length})`;
    $("qu").replaceChildren(...s.queue.map(q => Object.assign(document.createElement("li"), { textContent: [q.title, q.artist].filter(Boolean).join(" / ") })));
    $("er").textContent = s.locked ? T.rec : "";
    const key = s.track_id + "/" + s.cover;
    if (changed) { L = null; line = -2; $("ly").textContent = ""; if (s.track_id) { const d = await (await api("/lyrics")).json(); if (d.track_id === st.track_id) { L = d; words(); } } }
    if (key !== cover) {
      cover = key; $("cv").hidden = true;
      if (s.cover) { const b = await (await api("/cover")).blob(); URL.revokeObjectURL($("cv").src); $("cv").src = URL.createObjectURL(b); $("cv").hidden = false; }
    }
  }
  function words() {
    $("ly").replaceChildren(...(L.lines.length ? L.lines : [{ text: T.no }]).map(x => {
      const p = document.createElement("p"); p.textContent = x.text || "♪";
      if (x.translation) p.append(Object.assign(document.createElement("small"), { textContent: x.translation }));
      return p;
    }));
  }
  function frame() {
    if (st) {
      const t = Math.min(st.duration, st.time + (st.playing ? (performance.now() - at) / 1000 : 0));
      $("pr").value = st.duration ? t / st.duration : 0;
      if (L?.lines.length) {
        const x = t + L.offset + (st.offset || 0);
        let i = -1; while (i + 1 < L.lines.length && L.lines[i + 1].time <= x) i++;
        if (i !== line) {
          const ps = $("ly").children; ps[line]?.classList.remove("on"); line = i;
          const p = ps[Math.max(0, i)]; if (i >= 0) p.classList.add("on");
          $("ly").scrollTo({ top: p.offsetTop - $("ly").clientHeight / 2 + p.clientHeight / 2, behavior: "smooth" });
        }
      }
    }
    requestAnimationFrame(frame);
  }
  let timer;
  async function poll() {
    clearTimeout(timer);
    if (token && !document.hidden) {
      try { await take(await (await api("/state")).json()); } catch (e) { if (token && !e.status) $("er").textContent = T.lost; }
    }
    timer = setTimeout(poll, 700);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  for (const b of document.querySelectorAll("[data-a]")) b.onclick = async () => {
    try { await take(await (await api("/act", { action: b.dataset.a })).json()); } catch (e) { if (!e.status) $("er").textContent = T.lost; }
  };
  let vt;
  $("vo").oninput = () => { sliding = performance.now(); clearTimeout(vt); vt = setTimeout(() => api("/volume", { value: $("vo").value / 100 }).catch(() => {}), 80); };

  (async () => {
    try { const l = (await (await fetch("/hello")).json()).lang; T = TEXT[l] || T; document.documentElement.lang = l; } catch {}
    $("pt").textContent = T.pair; $("pb").textContent = T.go; $("vt").textContent = T.vol;
    for (const b of document.querySelectorAll(".st button")) b.textContent = T[b.dataset.a];
    for (const b of document.querySelectorAll("nav button")) b.setAttribute("aria-label", T[b.dataset.a]);
    const code = /^#(\d{6})$/.exec(location.hash)?.[1];
    if (code) history.replaceState(null, "", "/");  // 番号を履歴に残さない
    show();
    if (code && !token) await pair(code);
    poll(); requestAnimationFrame(frame);
  })();
})();
