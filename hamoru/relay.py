"""歌詞の位置を、画面の代わりに /live とデスクトップ歌詞へ流す（v2.2・DEVLOG #95）。

ふだんは画面（app.js）が流す。トレイに隠すと画面の描画が止まるので、画面から届かなくなったら Python 側が続ける。
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

log = logging.getLogger("hamoru.relay")
QUIET_SEC = 0.6  # 画面からこれだけ届かなければ代わる
TICK, KEEP = 0.2, 2.0


class Relay:
    def __init__(self, hub: Any, engine: Any, lyrics: Callable[[str], dict], clock: Callable[[], float] = time.monotonic) -> None:
        self.hub, self.engine, self.lyrics, self.clock = hub, engine, lyrics, clock
        self.ui_at = -1e9
        self.track: str | None = None  # 歌詞を流し終えた曲
        self.offset = 0.0
        self._last: tuple[bool, float, float] = (False, -1e9, 0.0)

    def from_ui(self, msg: dict) -> bool:
        """画面から届いた分。いま鳴っている曲と違う位置（曲を選んでいない画面など）は流さない。"""
        if msg.get("type") == "state":
            cur = self.engine.track_id
            if cur and msg.get("track_id") != cur:
                return False
            self.ui_at = self.clock()
        elif msg.get("type") == "lyrics":
            self.track = msg.get("track_id")
        return True

    async def tick(self) -> None:
        now = self.clock()
        if now - self.ui_at < QUIET_SEC or not self.hub.clients:
            return
        st = self.engine.status()
        tid = st["track_id"]
        if not tid or ":" in tid:  # 録音の試聴（take:…）には歌詞がない
            return
        if tid != self.track or self._last[1] < self.ui_at:  # 曲が替わった・画面から引き継いだ
            ly = await asyncio.to_thread(self.lyrics, tid)
            self.offset = ly["user_offset"]
            if tid != self.track:
                self.track = tid
                await self.hub.broadcast({"type": "lyrics", **ly})
        playing, at, t0 = self._last
        rate = float(st.get("rate") or 1)
        expect = t0 + ((now - at) * rate if playing else 0)
        if st["playing"] == playing and abs(st["time"] - expect) < 0.12 and now - at < KEEP and at > self.ui_at:
            return
        self._last = (st["playing"], now, st["time"])
        await self.hub.broadcast({"type": "state", "t": st["time"], "playing": st["playing"], "offset": self.offset, "rate": rate})

    async def run(self) -> None:
        while True:
            await asyncio.sleep(TICK)
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("歌詞の中継")
                await asyncio.sleep(2)
