"""裏で動かす（v2.2・DEVLOG #95）：全局ショートカット（マウスの横ボタンも）と、窓・トレイへの橋渡し。

- キーは Windows の RegisterHotKey を使う。ほかのアプリが先に使っている組み合わせは「taken」として知らせる。
- マウスの横ボタン・中ボタンは RegisterHotKey では取れないので、割り当てたときだけ低レベルのフックを置く。
- 窓・トレイ・デスクトップ歌詞は shell.py（アプリ画面のときだけ動く）。ブラウザ版では host が None のまま。
"""

from __future__ import annotations

import ctypes
import logging
import re
import sys
import threading
from typing import Any, Callable

from . import config, jukebox, player

log = logging.getLogger("hamoru.background")

ACTIONS = ("play", "prev", "next", "desk", "volup", "voldown", "mute", "forward", "back", "lead", "inst", "window")
STEP_VOL, STEP_SEC = 0.05, 10.0
notify: Callable[[dict], None] | None = None  # デスクトップ歌詞の設定が変わったとき（server が入れる）
host: Any = None  # shell.Shell（アプリ画面で開いているとき）

MODS = {"Alt": 1, "Ctrl": 2, "Shift": 4, "Win": 8}
MOUSE = {"MouseMiddle": 3, "MouseBack": 4, "MouseForward": 5}
KEYS = {
    "Space": 0x20, "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Enter": 0x0D, "Tab": 0x09, "Backspace": 0x08,
    "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22,
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
    **{f"F{i}": 0x6F + i for i in range(1, 25)}, **{f"Num{i}": 0x60 + i for i in range(10)},
    **{c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"},
}


def parse(combo: str) -> tuple[int, str, int]:
    """'Ctrl+Alt+Left' → (修飾キー, 'key', 仮想キー)。マウスは (修飾キー, 'mouse', 3〜5)。"""
    parts = re.split(r"\+(?!$)", combo.strip())
    mods = 0
    for m in parts[:-1]:
        if m not in MODS or mods & MODS[m]:
            raise ValueError(f"ショートカットが正しくありません: {combo}")
        mods |= MODS[m]
    key = parts[-1]
    if key in MOUSE:
        return mods, "mouse", MOUSE[key]
    if key not in KEYS:
        raise ValueError(f"ショートカットが正しくありません: {combo}")
    return mods, "key", KEYS[key]


def check(shortcuts: dict[str, Any]) -> dict[str, Any]:
    """画面から届いた設定を確かめる。空の文字列は「割り当てなし」。"""
    out: dict[str, Any] = {}
    for k in ("app_on", "global_on"):
        if k in shortcuts:
            out[k] = bool(shortcuts[k])
    for scope in ("app", "global"):
        if scope not in shortcuts:
            continue
        got: dict[str, str] = {}
        for act, combo in (shortcuts[scope] or {}).items():
            if act not in ACTIONS or not isinstance(combo, str):
                raise ValueError("ショートカットが正しくありません")
            if combo:
                mods, kind, vk = parse(combo)
                # 文字キーだけを全局で取ると、ほかのアプリで文字が打てなくなる
                if scope == "global" and kind == "key" and not mods & ~MODS["Shift"] and not 0x70 <= vk <= 0x87:
                    raise ValueError("後台のショートカットは Ctrl・Alt・Win と組み合わせてください")
            got[act] = combo
        out[scope] = got
    return out


# ---------- 操作 ----------
def act(name: str) -> None:
    e, box = player.engine, jukebox.box
    if name == "play":
        if e.status()["playing"]:
            e.pause()
        elif e.track_id:
            box._want()
            e.play()
    elif name == "next":
        box.next()
    elif name == "prev":
        box.prev()
    elif name in ("volup", "voldown"):
        v = box.prefs()["master"] + (STEP_VOL if name == "volup" else -STEP_VOL)
        box.set_prefs({"master": round(max(0.0, min(1.0, v)), 2)})
    elif name == "mute":
        box.set_silent(not box.silent)
    elif name in ("forward", "back"):
        st = e.status()
        if st["track_id"]:
            e.seek(max(0.0, min(st["duration"], st["time"] + (STEP_SEC if name == "forward" else -STEP_SEC))))
    elif name in ("lead", "inst"):
        box.set_prefs({"muted": {name: not box.prefs()["muted"].get(name, False)}})
    elif name == "desk":
        set_desk({"on": not config.load_settings()["desk"]["on"]})
    elif name == "window":
        if host:
            host.toggle_window()
    else:
        raise ValueError("unknown action")


def fire(name: str) -> None:
    """キーやトレイから。待たせず、失敗しても止めない。"""

    def run() -> None:
        try:
            act(name)
        except jukebox.NoTrack as e:
            log.info("%s: %s", name, e)
        except Exception:  # noqa: BLE001
            log.exception("操作 %s", name)

    threading.Thread(target=run, daemon=True).start()


# ---------- デスクトップ歌詞の設定 ----------
DESK_LAYOUTS = ("scroll", "scatter", "words", "album", "vinyl", "single", "double", "translation", "vertical",
                "wide", "lines", "stage", "stagger", "cover")
DESK_FX = {"bgm": ("clear", "cover"), "glow": ("off", "soft", "neon"), "pos": ("natural", "even"),
           "cut": ("shrink", "fade", "float", "slide", "back", "spring", "none"), "geo": bool, "next": bool, "cal": bool, "max": (2, 6), "gap": (0, 60),
           "tilt": (0, 20), "weight": (300, 900), "big": (0, 100), "speed": (50, 200), "dim": (10, 100), "keep": (0, 20)}
DESK_FONTS = ("yahei", "simhei", "simsun", "kaiti", "dengxian", "fangsong")


def _fx(name: str, v: Any) -> Any:
    rule = DESK_FX.get(name)
    if rule is bool:
        return bool(v)
    if rule and isinstance(rule[0], int):
        return max(rule[0], min(rule[1], int(v)))
    if rule and v in rule:
        return v
    raise ValueError("デスクトップ歌詞の設定が正しくありません")


def set_desk(patch: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for k, v in patch.items():
        if k in ("on", "locked"):
            clean[k] = bool(v)
        elif k == "size":
            clean[k] = max(14, min(64, int(v)))
        elif k == "bg":
            clean[k] = max(0, min(100, int(v)))
        elif k == "fx" and isinstance(v, dict):
            clean[k] = {n: _fx(n, x) for n, x in v.items()}
        elif k == "color" and re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)):
            clean[k] = v
        elif (k, v) in {*(("align", a) for a in ("left", "center", "right")), *(("layout", a) for a in DESK_LAYOUTS),
                        *(("font", a) for a in DESK_FONTS)}:
            clean[k] = v
        elif k in ("x", "y"):
            clean[k] = None if v is None else int(v)
        else:
            raise ValueError("デスクトップ歌詞の設定が正しくありません")
    desk = config.save_settings({"desk": clean})["desk"] if clean else config.load_settings()["desk"]
    if host and set(clean) - {"x", "y"}:
        host.sync_desk(desk)
    if notify:
        notify(desk)
    return desk


# ---------- キーの登録 ----------
class Hotkeys:
    """専用のスレッドでキーを登録して待つ（登録したスレッドにしか届かないため）。"""

    def __init__(self, on: Callable[[str], None] = fire) -> None:
        self.on = on
        self.state: dict[str, str] = {}  # 操作 → ok / taken
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._lock = threading.Lock()

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)  # WM_QUIT
            self._thread.join(3)
        self._thread = None

    def apply(self, shortcuts: dict[str, Any]) -> dict[str, str]:
        with self._lock:
            self.stop()
            self.state = {}
            binds = {a: parse(c) for a, c in shortcuts.get("global", {}).items() if c}
            if not shortcuts.get("global_on") or not binds or sys.platform != "win32":
                return {}
            ready = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(binds, ready), daemon=True, name="hamoru-hotkeys")
            self._thread.start()
            ready.wait(3)
            return dict(self.state)

    def _run(self, binds: dict[str, tuple[int, str, int]], ready: threading.Event) -> None:
        from ctypes import wintypes as w

        u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
        self._tid = k.GetCurrentThreadId()
        msg = w.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # メッセージの列を用意させる（stop が先に来ても届くように）
        ids: dict[int, str] = {}
        mouse: dict[tuple[int, int], str] = {}
        for i, (name, (mods, kind, vk)) in enumerate(binds.items(), 1):
            if kind == "mouse":
                self.state[name] = "taken" if (mods, vk) in mouse else "ok"
                mouse.setdefault((mods, vk), name)
            elif u.RegisterHotKey(None, i, mods | 0x4000, vk):  # MOD_NOREPEAT
                ids[i] = name
                self.state[name] = "ok"
            else:
                self.state[name] = "taken"
        hook = None
        if mouse:
            LRESULT = ctypes.c_ssize_t
            PROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)

            class MSLL(ctypes.Structure):
                _fields_ = [("pt", w.POINT), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]

            u.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
            u.CallNextHookEx.restype = LRESULT
            u.SetWindowsHookExW.argtypes = [ctypes.c_int, PROC, w.HINSTANCE, w.DWORD]
            u.SetWindowsHookExW.restype = w.HHOOK
            u.UnhookWindowsHookEx.argtypes = [w.HHOOK]
            k.GetModuleHandleW.restype = w.HMODULE
            held: set[int] = set()

            def proc(code: int, wp: int, lp: int) -> int:
                if code == 0 and wp in (0x0207, 0x0208, 0x020B, 0x020C):  # 中・横ボタンの押す／離す
                    d = ctypes.cast(lp, ctypes.POINTER(MSLL)).contents
                    btn = 3 if wp in (0x0207, 0x0208) else 3 + (d.data >> 16)
                    if wp in (0x0207, 0x020B):
                        mods = sum(b for vk, b in ((0x12, 1), (0x11, 2), (0x10, 4)) if u.GetAsyncKeyState(vk) & 0x8000)
                        mods |= 8 if (u.GetAsyncKeyState(0x5B) | u.GetAsyncKeyState(0x5C)) & 0x8000 else 0
                        if (mods, btn) in mouse:
                            held.add(btn)
                            self.on(mouse[(mods, btn)])
                            return 1
                    elif btn in held:  # 押したのを受け取ったら、離したのも渡さない
                        held.discard(btn)
                        return 1
                return u.CallNextHookEx(None, code, wp, lp)

            keep = PROC(proc)
            hook = u.SetWindowsHookExW(14, keep, k.GetModuleHandleW(None), 0)  # WH_MOUSE_LL
            if not hook:
                for name in mouse.values():
                    self.state[name] = "taken"
        ready.set()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in ids:  # WM_HOTKEY
                self.on(ids[msg.wParam])
        for i in ids:
            u.UnregisterHotKey(None, i)
        if hook:
            u.UnhookWindowsHookEx(hook)


hotkeys = Hotkeys()
