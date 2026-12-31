"""Hamoru Beat をアプリの画面（専用ウィンドウ）で起動する（v1.1・DEVLOG #14）。

    pythonw app.py          … 専用ウィンドウで起動（コンソール窓なし）
    python run.py           … 今までどおりブラウザで起動

画面は pywebview（Windows では Microsoft Edge WebView2）で表示する。
中身は v1.0 と同じ Web 画面とローカルサーバーなので、OBS 用の歌詞 URL（/live）もそのまま使える。
pywebview が使えない環境では、自動でブラウザ版に切り替える。
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST, PORT = "127.0.0.1", int(os.environ.get("HAMORU_PORT", 17890))  # HAMORU_PORT は開発のテスト用
URL = f"http://{HOST}:{PORT}/"
ICON = ROOT / "web" / "assets" / "icon.ico"
TITLE = "Hamoru Beat"
APP_ID = "kyouki0104.HamoruBeat"


def _setup_logging() -> None:
    log_dir = Path(os.environ.get("HAMORU_HOME", ROOT / "data")) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=log_dir / "app.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    # pythonw では標準出力がないので、print やライブラリの出力で落ちないようにする
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(log_dir / "app.log", "a", encoding="utf-8")


def server_running() -> bool:
    """すでに Hamoru Beat のサーバーが動いているか（2重起動を防ぐ）。"""
    try:
        with urllib.request.urlopen(URL + "api/system", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def port_in_use() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


class Server:
    """uvicorn を別スレッドで動かし、ウィンドウを閉じたら止める。"""

    def __init__(self):
        import uvicorn

        config = uvicorn.Config("hamoru.server:app", host=HOST, port=PORT, log_level="warning", log_config=None)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True, name="hamoru-server")

    def start(self, timeout: float = 30) -> None:
        self.thread.start()
        t0 = time.time()
        while time.time() - t0 < timeout:
            if server_running():
                return
            if not self.thread.is_alive():
                break
            time.sleep(0.2)
        raise RuntimeError("サーバーを起動できませんでした（data/logs/app.log を確認してください）")

    def stop(self) -> None:
        try:
            from hamoru import separation

            separation.stop_worker()  # 分離ワーカーを止めて GPU メモリを返す
        except Exception:
            logging.exception("stop worker")
        self.server.should_exit = True
        self.thread.join(timeout=5)


def _set_app_id() -> None:
    """タスクバーで python のアイコンではなく Hamoru Beat として表示されるようにする（Windows）。"""
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def _set_window_icon() -> None:
    """ウィンドウとタスクバーのアイコンを Hamoru Beat のロゴにする（Windows）。

    タイトルバーは v1.1 では Windows 標準のまま。v1.2 で枠なしウィンドウにして、画面と一体のタイトルバーにする（DEVLOG #21）。
    """
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    hwnd = 0
    for _ in range(200):  # 初回は WebView2 の準備で時間がかかることがあるので最大20秒待つ
        hwnd = user32.FindWindowW(None, TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        return
    if not ICON.exists():
        return
    IMAGE_ICON, LR_LOADFROMFILE, WM_SETICON = 1, 0x10, 0x80
    for size, which in ((16, 0), (32, 1)):
        h = user32.LoadImageW(None, str(ICON), IMAGE_ICON, size, size, LR_LOADFROMFILE)
        if h:
            user32.SendMessageW(hwnd, WM_SETICON, which, h)


def focus_existing_window() -> bool:
    """Hamoru Beat のウィンドウがもう開いていれば、最小化を戻して前面に出す（2重に開かない、v1.1）。"""
    if os.name != "nt":
        return False
    try:  # トレイに入っているときは、動いているアプリに開いてもらう（v2.2）
        urllib.request.urlopen(urllib.request.Request(URL + "api/background/show", method="POST"), timeout=2).close()
        return True
    except Exception:
        pass
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if not hwnd or not user32.IsWindowVisible(hwnd):
        return False
    SW_RESTORE = 9
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return True


_instance_mutex = None


def another_instance_running() -> bool:
    """Hamoru Beat のアプリ画面がすでに起動しているか（起動の途中も含む）。

    Windows の名前付きミューテックスを使う。ウィンドウを探すだけだと、1つ目がまだ準備中のときに
    2回目のダブルクリックをすると見つからず、ウィンドウが2つ開いてしまった（DEVLOG #22）。
    """
    global _instance_mutex
    if os.name != "nt":
        return False
    ERROR_ALREADY_EXISTS = 183
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _instance_mutex = kernel32.CreateMutexW(None, False, "Local\\HamoruBeat.App")
    return ctypes.get_last_error() == ERROR_ALREADY_EXISTS


class WindowApi:
    """画面の上部バーにある「最小化・最大化・閉じる」とサイズ変更を、JavaScript から呼べるようにする（v1.2）。

    v1.2 から枠なしウィンドウ（Windows 標準のタイトルバーなし）にしたため、これらを自分で用意する（DEVLOG #21）。
    属性名の先頭を _ にして、ウィンドウ本体は JavaScript 側に公開しない。
    """

    def __init__(self):
        self._window = None
        self._shell = None  # トレイ・✕ の動き（v2.2・DEVLOG #95）
        self._maximized = False

    def attach(self, window) -> None:
        self._window = window
        window.events.maximized += lambda *a: setattr(self, "_maximized", True)
        window.events.restored += lambda *a: setattr(self, "_maximized", False)

    def minimize(self):
        self._window.minimize()

    def toggle_maximize(self):
        if self._maximized:
            self._window.restore()
        else:
            self._window.maximize()
        self._maximized = not self._maximized
        return self._maximized

    def is_maximized(self):
        return self._maximized

    def close(self, choice=None):
        """✕。設定が「毎回きく」なら "ask" を返し、画面が quit / tray を選んでもらって呼び直す（v2.2）。"""
        if self._shell and choice in (None, "quit", "tray"):
            return self._shell.close(choice)
        self._window.destroy()

    def get_size(self):
        return [self._window.width, self._window.height]

    def resize(self, width, height):
        self._window.resize(int(width), int(height))


def initial_size() -> tuple[int, int]:
    """起動したときのウィンドウの大きさ（v1.2・DEVLOG #31 #33 #34）。

    設定の「起動時のウィンドウの大きさ」で決める。
      - 自動：画面（タスクバーを除く）の横 8 割（最大 1460）、縦 96%（最大 1080）
      - 指定：設定した幅と高さ
    使っている途中に変えた大きさは覚えない（毎回この大きさで開く）。
    """
    try:
        from hamoru.config import load_settings

        win = load_settings().get("window") or {}
        if win.get("mode") == "fixed":
            return max(1100, int(win.get("width", 1440))), max(700, int(win.get("height", 900)))
    except Exception:
        logging.exception("window settings")
    sw, sh = 1440, 900
    if os.name == "nt":
        try:
            class RECT(ctypes.Structure):
                _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
            rc = RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rc), 0)  # SPI_GETWORKAREA（実際のピクセル）
            scale = ctypes.windll.user32.GetDpiForSystem() / 96 if hasattr(ctypes.windll.user32, "GetDpiForSystem") else 1
            sw, sh = (rc.r - rc.l) / scale, (rc.b - rc.t) / scale
        except Exception:
            pass
    return int(max(1100, min(1460, sw * 0.8))), int(max(700, min(1080, sh * 0.96)))


def _round_corners() -> None:
    """枠なしウィンドウの角を Windows 11 らしく丸くする（Windows 10 では何もしない）。"""
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if hwnd:
        try:
            pref = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        except Exception:
            pass


def _start_now_playing() -> None:
    """Windows の「再生中」の表示に曲名を出す（DEVLOG #86）。うまくいかなくてもアプリは動かす。"""
    try:
        from hamoru import nowplaying

        nowplaying.start()
    except Exception:
        logging.exception("now playing")


def _start_shell(api: "WindowApi", window) -> None:
    """トレイ・ショートカット・デスクトップ歌詞（v2.2・DEVLOG #95）。うまくいかなくてもアプリは動かす。"""
    try:
        from hamoru import shell

        api._shell = shell.Shell(window, URL, ICON)
        api._shell.start()
    except Exception:
        logging.exception("shell")


def open_in_browser(reason: str) -> None:
    logging.warning("ブラウザ版で起動します: %s", reason)
    if server_running():
        webbrowser.open(URL)
        return
    import uvicorn

    threading.Timer(1.5, lambda: webbrowser.open(URL)).start()
    uvicorn.run("hamoru.server:app", host=HOST, port=PORT, log_level="warning")


def missing_parts() -> list[str]:
    """動くのに必要な部品のうち、入っていないもの（インストール版で準備が途中で止まったとき用・DEVLOG #72）。"""
    import importlib.util
    return [m for m in ("fastapi", "uvicorn", "numpy", "soundfile") if importlib.util.find_spec(m) is None]


def show_message(text: str) -> None:
    """pythonw ではコンソールがないので、Windows のメッセージボックスで伝える。"""
    logging.error(text)
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x30)
    else:
        print(text)


def main() -> None:
    _setup_logging()
    os.chdir(ROOT)
    _set_app_id()
    missing = missing_parts()
    if missing:
        show_message("Hamoru Beat の部品が足りません（" + ", ".join(missing) + "）。\n"
                     "スタートメニューの「Hamoru Beat の修復」を実行してください。\n\n"
                     "缺少运行组件。请运行开始菜单里的「Hamoru Beat の修復」。")
        return
    try:
        import webview
    except Exception as e:  # pywebview が入っていない
        open_in_browser(f"pywebview を読み込めません: {e}")
        return

    server = None
    if another_instance_running():
        # 1つ目がまだ準備中かもしれないので、ウィンドウが出てくるまで最大20秒待ってから前面に出す
        for _ in range(100):
            if focus_existing_window():
                logging.info("すでに開いているウィンドウを前面に出しました")
                return
            time.sleep(0.2)
        if server_running():
            logging.info("もう1つの Hamoru Beat が起動中のため、何もせずに終了します")
            return
        # ウィンドウもサーバーもない＝前のプロセスが終わりきらずに残っている。気にせず新しく起動する（DEVLOG #30）
        logging.warning("前の Hamoru Beat が残っていましたが、ウィンドウがないため新しく起動します")
    if server_running():
        logging.info("サーバーはすでに起動しています（ブラウザ版など）。ウィンドウだけ開きます")
    elif port_in_use():
        raise SystemExit(f"ポート {PORT} を別のアプリが使っています")
    else:
        server = Server()
        server.start()

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # GitHub や /live は普段のブラウザで開く
    # 上部バーのボタンや検索欄を押したときにウィンドウが動かないよう、バーそのもの（何もないところ）だけでドラッグする
    webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True
    api = WindowApi()
    width, height = initial_size()
    window = webview.create_window(TITLE, URL, width=width, height=height, min_size=(360, 300), background_color="#101217",
                                   frameless=True, easy_drag=False, shadow=True, js_api=api,
                          text_select=True)
    try:
        api.attach(window)
        webview.start(lambda: (_set_window_icon(), _round_corners(), _start_now_playing() if server else None, _start_shell(api, window) if server else None), private_mode=False, storage_path=str(Path(os.environ.get("HAMORU_HOME", ROOT / "data")) / "webview"))
    except Exception as e:  # WebView2 ランタイムがないなど
        logging.exception("webview")
        if server:
            server.stop()
        open_in_browser(f"アプリ画面を開けません: {e}")
        return
    if server:
        server.stop()
    logging.info("終了しました")
    # 裏で動くスレッド（WebView2・サーバー）が残ってプロセスが終わらないことがあったので、確実に終わらせる（DEVLOG #30）
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
