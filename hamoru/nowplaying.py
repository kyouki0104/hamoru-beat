"""Windows の「再生中」の表示に、いまの曲を知らせる（DEVLOG #86）。

音量キーを押したときの小窓や、曲名を読むほかのアプリは、Windows の公開の窓口
（SystemMediaTransportControls）から曲名・歌手・位置を受け取る。ブラウザや音楽アプリは自動で出るが、
player.py は音を機器へ直接出しているため、自分で知らせる必要がある。
- キーボードの再生・一時停止キーと、小窓からの位置の移動にも対応
- pywebview が使っている pythonnet だけで動く（新しい部品はいらない）
- 使えない環境（Windows 以外など）では何もしない。再生には影響させない
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

COVER_URL = "http://127.0.0.1:17890/api/tracks/{id}/cover?v={rev}"
TICK_SEC = 0.5
TIMELINE_SEC = 4.0  # 普通に進んでいる間は、Windows 側が自分で進めるのでときどきでよい
META_SEC = 3.0  # 曲名やジャケットの編集を反映する間隔

log = logging.getLogger(__name__)


class WindowsBackend:
    """pythonnet から WinRT を呼ぶ。"""

    def __init__(self, on_button: Callable[[str], None], on_seek: Callable[[float], None]) -> None:
        import clr

        clr.AddReference("System.Runtime.WindowsRuntime")
        import System

        self._sys = System
        self._player = System.Activator.CreateInstance(self._type("Windows.Media.Playback.MediaPlayer"))
        self._player.CommandManager.IsEnabled = False  # 曲は渡さず、表示の窓口だけを使う
        self._c = self._player.SystemMediaTransportControls
        self._c.IsPlayEnabled = True
        self._c.IsPauseEnabled = True
        self._c.IsNextEnabled = True  # 前の曲・次の曲（v2.1・DEVLOG #94）
        self._c.IsPreviousEnabled = True
        self._on_button = lambda _s, a: on_button(str(a.Button))
        self._on_seek = lambda _s, a: on_seek(a.RequestedPlaybackPosition.TotalSeconds)
        self._c.ButtonPressed += self._on_button
        self._c.PlaybackPositionChangeRequested += self._on_seek

    def _type(self, name: str):  # noqa: ANN202
        t = self._sys.Type.GetType(name + ", Windows, ContentType=WindowsRuntime")
        if t is None:
            raise RuntimeError(f"{name} がありません")
        return t

    def _enum(self, name: str, value: str):  # noqa: ANN202
        return self._sys.Enum.Parse(self._type(name), value)

    def show(self, title: str, artist: str, cover: str | None) -> None:
        self._c.IsEnabled = True
        u = self._c.DisplayUpdater
        u.ClearAll()
        u.Type = self._enum("Windows.Media.MediaPlaybackType", "Music")
        u.MusicProperties.Title = title
        u.MusicProperties.Artist = artist
        if cover:
            ref = self._type("Windows.Storage.Streams.RandomAccessStreamReference")
            args = self._sys.Array[self._sys.Object]([self._sys.Uri(cover)])
            u.Thumbnail = ref.GetMethod("CreateFromUri").Invoke(None, args)
        u.Update()

    def status(self, playing: bool) -> None:
        self._c.PlaybackStatus = self._enum("Windows.Media.MediaPlaybackStatus", "Playing" if playing else "Paused")

    def timeline(self, pos: float, duration: float) -> None:
        span = self._sys.TimeSpan.FromSeconds
        t = self._sys.Activator.CreateInstance(
            self._type("Windows.Media.SystemMediaTransportControlsTimelineProperties"))
        t.EndTime = t.MaxSeekTime = span(float(duration))
        t.Position = span(float(min(pos, duration)))
        self._c.UpdateTimelineProperties(t)

    def hide(self) -> None:
        self._c.DisplayUpdater.ClearAll()
        self._c.DisplayUpdater.Update()
        self._c.IsEnabled = False


class Reporter:
    """再生エンジンの状態を見て、変わったところだけを知らせる。"""

    def __init__(self, engine: Any, read_meta: Callable[[str], dict], clock: Callable[[], float] = time.monotonic,
                 jump: dict[str, Callable[[], Any]] | None = None) -> None:
        self.jump = jump or {}
        self.engine, self.read_meta, self.clock = engine, read_meta, clock
        self.backend: Any = None
        self._track: str | None = None
        self._shown: tuple | None = None
        self._playing: bool | None = None
        self._pos, self._at, self._meta_at = 0.0, 0.0, 0.0

    def on_button(self, name: str) -> None:
        act = {"Play": self.engine.play, "Pause": self.engine.pause, **self.jump}.get(name)
        if act:  # 出力先を開くのに時間がかかることがあるので、Windows の呼び出しを待たせない
            def run() -> None:
                try:
                    act()
                except Exception as e:  # noqa: BLE001  次の曲がないときなど
                    log.info("%s: %s", name, e)

            threading.Thread(target=run, daemon=True).start()

    def on_seek(self, sec: float) -> None:
        self.engine.seek(sec)

    def tick(self) -> None:
        st, now = self.engine.status(), self.clock()
        tid = st["track_id"]
        if not tid:
            if self._track:
                self.backend.hide()
            self._track = self._shown = self._playing = None
            return
        changed = tid != self._track
        if changed or now - self._meta_at >= META_SEC:
            self._meta_at = now
            try:
                m = self.read_meta(tid)
            except (OSError, ValueError):  # 消した・書き込み中。次の回にもう一度
                m = None
            if m is not None:
                cover = COVER_URL.format(id=tid, rev=m.get("cover_rev") or 0) if m.get("has_cover") else None
                shown = (m.get("title") or "", m.get("artist") or "", cover)
                if changed or shown != self._shown:
                    self.backend.show(*shown)
                    self._shown = shown
                self._track = tid
        playing = bool(st["playing"])
        flipped = changed or playing != self._playing
        if flipped:
            self.backend.status(playing)
            self._playing = playing
        expect = self._pos + (now - self._at if playing else 0.0)
        if flipped or abs(st["time"] - expect) > 1.0 or (playing and now - self._at >= TIMELINE_SEC):
            self.backend.timeline(st["time"], st["duration"])
            self._pos, self._at = st["time"], now


def _run(rep: Reporter) -> None:
    try:
        rep.backend = WindowsBackend(rep.on_button, rep.on_seek)
    except Exception as e:  # noqa: BLE001
        log.warning("Windows の再生中の表示は使えません: %s", e)
        return
    fails = 0
    while fails < 5:
        try:
            rep.tick()
            fails = 0
        except Exception:  # noqa: BLE001
            fails += 1
            log.exception("再生中の表示の更新")
        time.sleep(TICK_SEC)


def start() -> None:
    from . import jukebox, library, player

    if player.available():
        threading.Thread(target=_run, args=(Reporter(player.engine, library.read_meta,
                                                       jump={"Next": jukebox.box.next, "Previous": jukebox.box.prev}),), daemon=True,
                         name="hamoru-nowplaying").start()
