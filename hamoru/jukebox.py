"""続けて歌う（v2.1・DEVLOG #94）：前の曲／次の曲、「次に歌う」の列、曲が終わったあとの動き、音量の記憶。

曲送りを Python 側に置くのは、窓を隠していても（v2.2 のトレイ）次の曲へ進めるようにするため。
- 列（queue）と、いま流している並び（context）は data/queue.json に保存する。
- 音量・ミュート・終わったあとの動きは settings.json の playback に保存する。
"""

from __future__ import annotations

import json
import logging
import random
import threading
import time
import uuid
from typing import Any

from . import config, library, plays, stage
from . import player as _player

log = logging.getLogger("hamoru.jukebox")
PATH = config.DATA_DIR / "queue.json"
END_MODES = ("stop", "next", "loop", "one", "shuffle")  # 止まる・次の曲・並びをくり返す・1 曲をくり返す・ばらばら
RESTART_SEC = 3.0  # 「前の曲」を押したとき、これより進んでいたら曲の頭に戻る
SAVE_DELAY = 0.5
AHEAD_SEC = 20.0
QUEUE_MAX, HISTORY_MAX = 500, 100


class NoTrack(Exception):
    """移る先の曲がない。"""


def _clamp(v: Any) -> float:
    v = float(v)
    if v != v:
        raise ValueError("音量が正しくありません")
    return max(0.0, min(1.5, v))


class Jukebox:
    def __init__(self, engine: Any = None) -> None:
        self.engine = engine or _player.engine
        self.lock = threading.RLock()  # 曲の切り替えを 1 つずつにする
        self.history: list[str] = []
        self.queue: list[dict[str, str]] = []
        self.context: list[str] = []
        self._timer: threading.Timer | None = None
        self._pending: dict[str, Any] = {}
        self._plock = threading.Lock()
        self._seen_end = False
        self._ahead_of = -1
        self._watching = False
        self.hold = ""  # 録音中など、曲を替えてはいけない理由（v2.4）
        self.silent = False  # 一時的なミュート（保存しない。開き直したら音が出る・v2.2）
        self._load()

    # ---------- 保存 ----------
    def _load(self) -> None:
        try:
            d = json.loads(PATH.read_text(encoding="utf-8"))
            self.queue = [{"qid": str(q["qid"]), "track_id": str(q["track_id"])} for q in d.get("queue", [])]
            self.context = [str(t) for t in d.get("context", [])]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.queue, self.context = [], []

    def _save(self) -> None:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps({"queue": self.queue, "context": self.context}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(PATH)

    def prefs(self) -> dict[str, Any]:
        with self._plock:
            return config._merge(config.load_settings()["playback"], self._pending)

    def set_prefs(self, patch: dict[str, Any], apply: bool = True) -> dict[str, Any]:
        """音量のつまみは続けて何度も届くので、少し待ってからまとめて保存する。"""
        clean: dict[str, Any] = {}
        if patch.get("end") is not None:
            if patch["end"] not in END_MODES:
                raise ValueError("終わったあとの動きが正しくありません")
            clean["end"] = patch["end"]
        if patch.get("master") is not None:
            clean["master"] = _clamp(patch["master"])
        for key, conv in (("levels", _clamp), ("muted", bool)):
            vals = {s: conv(v) for s, v in (patch.get(key) or {}).items() if s in library.STEM_NAMES}
            if vals:
                clean[key] = vals
        if apply:
            if "master" in clean:
                self.silent = False
                self.engine.set_master(clean["master"])
            for s in set(clean.get("levels", {})) | set(clean.get("muted", {})):
                self.engine.set_stem(s, clean.get("levels", {}).get(s), clean.get("muted", {}).get(s))
        if clean:
            with self._plock:
                self._pending = config._merge(self._pending, clean)
                if self._timer is None:
                    self._timer = threading.Timer(SAVE_DELAY, self.flush)
                    self._timer.daemon = True
                    self._timer.start()
        return self.prefs()

    def set_silent(self, on: bool) -> None:
        self.silent = bool(on)
        self.engine.set_master(0.0 if self.silent else self.prefs()["master"])

    def flush(self) -> None:
        with self._plock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._pending:
                config.save_settings({"playback": self._pending})
                self._pending = {}

    # ---------- 曲を開く ----------
    def _paths(self, track_id: str) -> dict:
        try:
            meta = library.read_meta(track_id)
            if meta.get("status", "done") != "done":
                return {}
            paths = {s: library.stem_path(track_id, s) for s in meta.get("stems", [])}
        except (ValueError, OSError):
            return {}
        return {s: p for s, p in paths.items() if p.exists()}

    def _want(self) -> None:
        """出力先が閉じていたら、設定の出力先で開くように伝える。"""
        if not self.engine.stream_open():
            a = config.load_settings().get("audio") or {}
            self.engine.want = {"device": a.get("device", ""), "exclusive": bool(a.get("exclusive")), "pair": int(a.get("pair") or 0)}

    def open(self, track_id: str, play: bool = True, remember: bool = True) -> bool:
        """曲を読み込む。音量とミュートは前の曲のまま（曲を替えてもメインボーカルは勝手に戻らない）。"""
        if self.hold:
            raise ValueError(self.hold)
        with self.lock:
            paths = self._paths(track_id)
            if not paths:
                return False
            before = self.engine.track_id
            p = self.prefs()
            self._want()
            self.engine.set_master(0.0 if self.silent else p["master"])
            self.engine.load(track_id, paths, p["levels"], p["muted"], key=library.key_of(track_id))
            if self.engine.track_id != track_id:  # 読んでいる間に別の曲が選ばれた
                return True
            self.engine.set_sections(stage.sections_of(track_id))
            if remember and before and before != track_id:
                self.history = [*self.history, before][-HISTORY_MAX:]
            self._seen_end = False
            if play:
                self.engine.play()
            return True

    def start(self, track_id: str, context: list[str] | None = None, play: bool = True) -> None:
        with self.lock:
            if not self.open(track_id, play):
                raise NoTrack("曲が見つかりません")
            if context is not None:
                self.context = list(dict.fromkeys(context))
                self._save()

    def next(self, play: bool | None = None) -> str:
        """列の先頭 → なければ、いまの並びの次。開けない曲は飛ばす。"""
        with self.lock:
            play = self.engine.status()["playing"] if play is None else play
            if self.hold:
                raise ValueError(self.hold)
            while self.queue:
                q = self.queue.pop(0)
                self._save()
                if self.open(q["track_id"], play):
                    return q["track_id"]
            cur = self.engine.track_id
            end = self.prefs()["end"]
            at = self.context.index(cur) + 1 if cur in self.context else 0
            rest = self.context[at:]
            if end == "loop":
                rest = rest + self.context[:at]
            elif end == "shuffle":  # 最近流した曲は後回しにする
                late = set(self.history[-(len(self.context) // 2):]) if len(self.context) > 2 else set()
                rest = sorted(self.context, key=lambda t: (t in late, random.random()))
            for t in rest:
                if t != cur and self.open(t, play):
                    return t
            raise NoTrack("次の曲がありません")

    def prev(self) -> str:
        with self.lock:
            st = self.engine.status()
            cur, play = self.engine.track_id, st["playing"]
            if self.hold:
                raise ValueError(self.hold)
            if cur and st["time"] > RESTART_SEC:
                self.engine.seek(0)
                return cur
            while self.history:
                t = self.history.pop()
                if t != cur and self.open(t, play, remember=False):
                    return t
            if cur in self.context:
                for t in reversed(self.context[: self.context.index(cur)]):
                    if self.open(t, play, remember=False):
                        return t
            if cur:
                self.engine.seek(0)
                return cur
            raise NoTrack("前の曲がありません")

    # ---------- 列 ----------
    def state(self) -> dict[str, Any]:
        with self.lock:
            items = []
            for q in self.queue:
                try:
                    m = library.read_meta(q["track_id"])
                except (ValueError, OSError):
                    continue
                items.append({**q, "title": m.get("title", ""), "artist": m.get("artist", ""),
                              "duration": m.get("duration"), "has_cover": bool(m.get("has_cover"))})
            return {"queue": items, "context": list(self.context), "track_id": self.engine.track_id,
                    "playback": self.prefs()}

    def add(self, track_ids: list[str], first: bool = False) -> dict[str, Any]:
        with self.lock:
            new = [{"qid": uuid.uuid4().hex[:10], "track_id": t} for t in track_ids if self._paths(t)]
            if track_ids and not new:
                raise NoTrack("曲が見つかりません")
            if len(self.queue) + len(new) > QUEUE_MAX:
                raise ValueError(f"列に入れられるのは {QUEUE_MAX} 曲までです")
            self.queue = new + self.queue if first else self.queue + new
            self._save()
            return self.state()

    def reorder(self, qids: list[str]) -> dict[str, Any]:
        """指定された順に並べる。届いていない分（ほかの画面で足した曲）は後ろに残す。"""
        with self.lock:
            by = {q["qid"]: q for q in self.queue}
            head = [by.pop(i) for i in qids if i in by]
            self.queue = head + [q for q in self.queue if q["qid"] in by]
            self._save()
            return self.state()

    def replace(self, track_ids: list[str]) -> dict[str, Any]:
        """列をまるごと入れ替える（v2.0 の画面：並べ替え・取り消し・追加をまとめて送る）。"""
        with self.lock:
            if len(track_ids) > QUEUE_MAX:
                raise ValueError(f"列に入れられるのは {QUEUE_MAX} 曲までです")
            self.queue = [{"qid": uuid.uuid4().hex[:10], "track_id": t} for t in track_ids if self._paths(t)]
            self._save()
            return self.state()

    def remove(self, qid: str | None = None) -> dict[str, Any]:
        with self.lock:
            self.queue = [q for q in self.queue if qid is not None and q["qid"] != qid]
            self._save()
            return self.state()

    def forget(self, track_id: str) -> None:
        """ライブラリから消した曲を、列・並び・履歴からも外す。"""
        with self.lock:
            self.queue = [q for q in self.queue if q["track_id"] != track_id]
            self.context = [t for t in self.context if t != track_id]
            self.history = [t for t in self.history if t != track_id]
            self._save()

    # ---------- 曲が終わったとき ----------
    def _ahead(self) -> None:
        """残り 20 秒になったら、次の曲を先に読んでおく（次が決まっているときだけ）。"""
        e = self.engine
        if self.hold or not e.playing or ":" in (e.track_id or "") or not e.length or e.length - e.pos > AHEAD_SEC * e.sr or self._ahead_of == e._load_no:
            return
        self._ahead_of = e._load_no
        end, cur = self.prefs()["end"], e.track_id
        if end in ("stop", "one"):
            return
        t = self.queue[0]["track_id"] if self.queue else None
        if t is None and end in ("next", "loop") and cur in self.context:
            i = self.context.index(cur) + 1
            rest = self.context[i:] + (self.context[: i - 1] if end == "loop" else [])
            t = rest[0] if rest else None
        paths = self._paths(t) if t and t != cur else {}
        if paths:
            threading.Thread(target=e.prefetch, args=(paths, library.key_of(t)), daemon=True, name="hamoru-prefetch").start()

    def tick(self) -> None:
        if not self.engine.ended:
            self._seen_end = False
            return
        if self._seen_end or self.hold:
            return
        with self.lock:
            if not self.engine.ended:  # 待っている間に、もう一度再生・別の曲
                return
            self._seen_end = True
            end = self.prefs()["end"]
            if end == "one":
                self._want()
                self.engine.play()
            elif end != "stop":
                try:
                    self.next(play=True)
                except NoTrack:
                    pass  # 最後の曲。止まったままにする

    def watch(self) -> None:
        if self._watching:
            return
        self._watching = True

        def run() -> None:
            while True:
                time.sleep(0.15)
                try:
                    self.tick()
                    self._ahead()
                    plays.tick(self.engine)
                except Exception:  # noqa: BLE001
                    log.exception("曲送り")

        threading.Thread(target=run, daemon=True, name="hamoru-jukebox").start()


box = Jukebox()
