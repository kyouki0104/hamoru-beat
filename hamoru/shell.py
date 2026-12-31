"""アプリの窓まわり（v2.2・DEVLOG #95）：トレイ、✕ を押したときの動き、デスクトップ歌詞の窓。

pywebview が使っている WinForms（pythonnet）だけで作る。新しい部品はいらない。
窓やトレイに触るのは必ず画面のスレッド（_ui）から。
"""

from __future__ import annotations

import ctypes
import logging
import threading
from pathlib import Path
from typing import Any

from . import background, config, jukebox, library, player

log = logging.getLogger("hamoru.shell")
CLOSE_MODES = ("quit", "tray", "ask")
LIVE_TITLE = "Hamoru Beat 歌詞"
DESK_TITLE = "Hamoru Beat Desktop Lyrics"
TEXT = {
    "ja": dict(show="Hamoru Beat を開く", play="再生・一時停止", prev="前の曲", next="次の曲", desk="デスクトップ歌詞", lock="歌詞の位置を固定",
               keys="どこでも使えるショートカット", keep="✕ を押したらトレイに入れる", quit="終了", none="曲が選ばれていません", tip="トレイで動いています"),
    "zh": dict(show="打开 Hamoru Beat", play="播放／暂停", prev="上一首", next="下一首", desk="桌面歌词", lock="锁定歌词位置",
               keys="后台全局快捷键", keep="点 ✕ 时收到托盘", quit="退出", none="没有选择歌曲", tip="正在托盘中运行"),
    "en": dict(show="Open Hamoru Beat", play="Play / Pause", prev="Previous", next="Next", desk="Desktop lyrics", lock="Lock lyrics position",
               keys="Global shortcuts", keep="Keep in tray when closed", quit="Quit", none="No song selected", tip="Running in the tray"),
}


class Shell:
    def __init__(self, window: Any, url: str, icon: Path) -> None:
        self.window, self.url, self.icon_path = window, url, icon
        self.desk: Any = None
        self.live: Any = None  # 配信ソフトで取り込む窓（v2.3）
        self.tray: Any = None
        self.quitting = False
        self.visible = True
        self._desk_lock = threading.RLock()
        self._move_timer: threading.Timer | None = None
        window.events.closing += self._closing
        window.events.closed += self._closed

    # ---------- 共通 ----------
    def _ui(self, fn: Any) -> None:
        from System import Func, Type

        def run() -> None:
            try:
                fn()
            except Exception:  # noqa: BLE001  画面のスレッドで投げるとアプリごと落ちる
                log.exception("窓の操作")

        form = self.window.native
        form.Invoke(Func[Type](run)) if form.InvokeRequired else run()

    def _t(self) -> dict[str, str]:
        return TEXT.get(config.load_settings().get("ui_lang", "ja"), TEXT["ja"])

    def start(self) -> None:
        background.host = self
        self._ui(self._make_tray)
        s = config.load_settings()
        background.hotkeys.apply(s["shortcuts"])
        self.sync_desk(s["desk"])

    # ---------- 窓 ----------
    def show_window(self) -> None:
        def go() -> None:
            import System.Windows.Forms as F

            f = self.window.native
            f.Show()
            if f.WindowState == F.FormWindowState.Minimized:
                f.WindowState = F.FormWindowState.Normal
            f.Activate()
            ctypes.windll.user32.SetForegroundWindow(f.Handle.ToInt32())

        self._ui(go)
        self.visible = True

    def hide_window(self) -> None:
        self._ui(lambda: self.window.native.Hide())
        self.visible = False

    def toggle_window(self) -> None:
        f = self.window.native
        front = ctypes.windll.user32.GetForegroundWindow() == f.Handle.ToInt32()
        self.hide_window() if self.visible and front else self.show_window()

    def close(self, choice: str | None = None) -> str:
        """画面の ✕ から。choice がなければ設定に従う。'ask' を返したら、画面が選んでもらう。"""
        mode = choice or config.load_settings().get("close", "quit")
        if mode == "ask":
            return "ask"
        if mode == "tray" and self.tray:
            self.hide_window()
            return "tray"
        self.quit()
        return "quit"

    def pick_folder(self, start: str = "") -> str:
        """フォルダを選ぶ Windows の窓。取り消したら ""。"""
        import webview

        kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        got = self.window.create_file_dialog(kind, directory=start if start and Path(start).is_dir() else "")
        return str(got[0]) if got else ""

    def pick_save(self, name: str, kind: str) -> str:
        """保存する場所を選ぶ Windows の窓。取り消したら ""。"""
        import webview

        save = webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG
        start = Path.home() / "Downloads"
        got = self.window.create_file_dialog(save, directory=str(start) if start.is_dir() else "", save_filename=name, file_types=(kind,))
        return str(got if isinstance(got, str) else got[0]) if got else ""

    def quit(self) -> None:
        self.quitting = True
        self.window.destroy()

    def _closing(self) -> bool | None:
        # タスクバーの「閉じる」や Alt+F4。Windows の終了中（SM_SHUTTINGDOWN）は止めない
        if self.quitting or not self.tray or ctypes.windll.user32.GetSystemMetrics(0x2000):
            return None
        if config.load_settings().get("close", "quit") == "quit":
            return None
        threading.Thread(target=self.hide_window, daemon=True).start()
        return False

    def _closed(self) -> None:
        self.quitting = True
        background.hotkeys.stop()
        self.remove_tray()
        with self._desk_lock:
            if self.desk:
                try:
                    self.desk.destroy()
                except Exception:  # noqa: BLE001
                    log.exception("デスクトップ歌詞を閉じる")
                self.desk = None
        self.close_live()

    # ---------- 配信用の窓（v2.3・DEVLOG #96） ----------
    def open_live(self) -> None:
        import webview

        if self.live:
            self._ui(lambda: self.live.native.Activate())
            return
        v = config.load_settings()["live"].get("orientation") == "vertical"
        win = webview.create_window(LIVE_TITLE, self.url + "live", width=540 if v else 960, height=960 if v else 540,
                                    min_size=(240, 180), background_color="#000000")

        def closed() -> None:
            if self.live is win:
                self.live = None

        win.events.closed += closed
        self.live = win

    def close_live(self) -> None:
        win, self.live = self.live, None
        if win:
            try:
                win.destroy()
            except Exception:  # noqa: BLE001
                log.exception("配信用の窓を閉じる")

    # ---------- トレイ ----------
    def _make_tray(self) -> None:
        import System.Windows.Forms as F
        from System.Drawing import Icon

        tray = F.NotifyIcon()
        tray.Icon = Icon(str(self.icon_path))
        tray.Text = "Hamoru Beat"
        menu = F.ContextMenuStrip()
        items: dict[str, Any] = {}

        def add(key: str, fn: Any = None) -> None:
            it = F.ToolStripMenuItem("")
            if fn:
                it.Click += lambda _s, _e: threading.Thread(target=self._safe, args=(fn,), daemon=True).start()
            else:
                it.Enabled = False
            items[key] = it
            menu.Items.Add(it)

        def flip(section: str, key: str) -> Any:
            def go() -> None:
                cur = config.load_settings()[section][key]
                if section == "desk":
                    background.set_desk({key: not cur})
                else:
                    background.hotkeys.apply(config.save_settings({section: {key: not cur}})[section])
            return go

        add("song")
        menu.Items.Add(F.ToolStripSeparator())
        for k in ("play", "prev", "next"):
            add(k, lambda k=k: background.act(k))
        menu.Items.Add(F.ToolStripSeparator())
        add("desk", flip("desk", "on"))
        add("lock", flip("desk", "locked"))
        add("keys", flip("shortcuts", "global_on"))
        add("keep", lambda: config.save_settings({"close": "quit" if config.load_settings().get("close") == "tray" else "tray"}))
        menu.Items.Add(F.ToolStripSeparator())
        add("show", self.show_window)
        add("quit", self.quit)

        def opening(_s: Any, _e: Any) -> None:
            try:
                t, s = self._t(), config.load_settings()
                for k, it in items.items():
                    it.Text = t.get(k, "")
                items["song"].Text = self._song() or t["none"]
                items["desk"].Checked = bool(s["desk"]["on"])
                items["lock"].Checked, items["lock"].Enabled = bool(s["desk"]["locked"]), bool(s["desk"]["on"])
                items["keys"].Checked = bool(s["shortcuts"]["global_on"])
                items["keep"].Checked = s.get("close") == "tray"
            except Exception:  # noqa: BLE001
                log.exception("トレイのメニュー")

        def click(_s: Any, e: Any) -> None:
            if e.Button == F.MouseButtons.Left:
                threading.Thread(target=self._safe, args=(self.show_window,), daemon=True).start()

        opening(None, None)
        menu.Opening += opening
        tray.MouseClick += click
        tray.ContextMenuStrip = menu
        tray.Visible = True
        self.tray, self._menu, self.items = tray, menu, items

    @staticmethod
    def _safe(fn: Any) -> None:
        try:
            fn()
        except jukebox.NoTrack:
            pass
        except Exception:  # noqa: BLE001
            log.exception("トレイの操作")

    @staticmethod
    def _song() -> str:
        try:
            m = library.read_meta(player.engine.track_id or "")
            text = " ／ ".join(x for x in (m.get("title"), m.get("artist")) if x)
            return (text[:57] + "…" if len(text) > 58 else text).replace("&", "&&")
        except (OSError, ValueError):
            return ""

    def remove_tray(self) -> None:
        """消さずに終わると、アイコンだけがトレイに残る。"""
        tray, self.tray = self.tray, None
        if tray:
            try:
                tray.Visible = False
                tray.Dispose()
            except Exception:  # noqa: BLE001
                log.exception("トレイを消す")

    # ---------- デスクトップ歌詞 ----------
    @staticmethod
    def desk_size(d: dict[str, Any]) -> tuple[int, int]:
        fs = d["size"]
        if d["layout"] == "vertical":
            return max(200, int(fs * 4.2)), 640
        rows = {"single": 1, "scatter": 1.4, "words": 3.1, "scroll": 3, "lines": 5, "wide": 1, "stage": 1.9, "stagger": 2.2}.get(d["layout"], 2)
        return 960, int(fs * 1.45 * rows + 64)

    def sync_desk(self, d: dict[str, Any]) -> None:
        with self._desk_lock:
            if self.quitting:
                return
            if not d["on"]:
                if self.desk:
                    self.desk.destroy()
                    self.desk = None
                return
            w, h = self.desk_size(d)
            if self.desk is None:
                self._open_desk(d, w, h)
            else:
                self.desk.resize(w, h)
                x, y = self._inside(self.desk.x, self.desk.y, w, h)
                if (x, y) != (self.desk.x, self.desk.y):
                    self.desk.move(x, y)
            self._lock_style(bool(d["locked"]))

    def _open_desk(self, d: dict[str, Any], w: int, h: int) -> None:
        import webview

        x, y = self._place(d, w, h)
        win = webview.create_window(DESK_TITLE, self.url + "desk", width=w, height=h, x=x, y=y, min_size=(160, 60),
                                    frameless=True, easy_drag=True, on_top=True, transparent=True, focus=False,
                                    shadow=False, resizable=False)
        win.events.loaded.wait(15)
        win.events.moved += lambda *a: self._moved(win)

        def closed() -> None:
            if self.desk is win:
                self.desk = None

        win.events.closed += closed
        self.desk = win

    @staticmethod
    def _screens() -> list[tuple[int, int, int, int]]:
        """作業領域（左・上・右・下）。主画面が先頭。大きさは 96 dpi に直したもの。"""
        import System.Windows.Forms as F

        k = ctypes.windll.user32.GetDpiForSystem() / 96
        out = sorted(F.Screen.AllScreens, key=lambda s: not s.Primary)
        return [tuple(int(v / k) for v in (a.Left, a.Top, a.Right, a.Bottom)) for a in (s.WorkingArea for s in out)]

    @classmethod
    def _inside(cls, x: int, y: int, w: int, h: int) -> tuple[int, int]:
        """窓の中心がある画面からはみ出さないようにする。どの画面にもなければ主画面へ。"""
        scr = cls._screens()
        cx, cy = x + w / 2, y + min(h, 60) / 2
        l, t, r, b = next((s for s in scr if s[0] <= cx < s[2] and s[1] <= cy < s[3]), scr[0])
        return max(l, min(x, r - w)), max(t, min(y, b - h))

    @classmethod
    def _place(cls, d: dict[str, Any], w: int, h: int) -> tuple[int, int]:
        if d.get("x") is not None and d.get("y") is not None:
            return cls._inside(d["x"], d["y"], w, h)
        l, _t, r, b = cls._screens()[0]
        return l + (r - l - w) // 2, b - h - 40

    def _moved(self, win: Any) -> None:
        if self._move_timer:
            self._move_timer.cancel()

        def save() -> None:
            if self.desk is win:
                try:
                    background.set_desk({"x": win.x, "y": win.y})
                except Exception:  # noqa: BLE001
                    log.exception("歌詞の位置の保存")

        self._move_timer = threading.Timer(0.6, save)
        self._move_timer.daemon = True
        self._move_timer.start()

    def _lock_style(self, locked: bool) -> None:
        """固定中はマウスを下の窓へ通す。Alt+Tab とタスクバーには出さない。"""

        def go() -> None:
            f = self.desk.native
            if f.BackColor.ToArgb() & 0xFFFFFF:  # 大きさを変えると窓の地の色が塗られる。枠を全面に広げると、黒は透明として扱われる
                from System.Drawing import Color

                f.BackColor = Color.Black
                ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(f.Handle.ToInt32(), ctypes.byref((ctypes.c_int * 4)(-1, -1, -1, -1)))
            # ShowInTaskbar は変えない。窓が作り直されて WebView2 の準備が止まる。TOOLWINDOW だけで出なくなる
            u, hwnd = ctypes.windll.user32, f.Handle.ToInt32()
            ex = u.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80  # NOACTIVATE | TOOLWINDOW
            ex = ex | 0x80020 if locked else ex & ~0x80020  # LAYERED | TRANSPARENT
            u.SetWindowLongW(hwnd, -20, ex)
            if locked:
                u.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
            f.TopMost = True

        self._ui(go)
