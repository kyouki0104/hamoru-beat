"""Hamoru Beat をアプリの画面（専用ウィンドウ）で起動する（v1.1・DEVLOG #14）。

    pythonw app.py          … 専用ウィンドウで起動（コンソール窓なし）
    python run.py           … 今までどおりブラウザで起動

画面は pywebview（Windows では Microsoft Edge WebView2）で表示する。
中身は v1.0 と同じ Web 画面とローカルサーバーなので、OBS 用の歌詞 URL（/live）もそのまま使える。
pywebview が使えない環境では、自動でブラウザ版に切り替える。
"""

from __future__ import annotations

import ctypes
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
HOST, PORT = "127.0.0.1", 17890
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
    """ウィンドウとタスクバーのアイコンを Hamoru Beat のロゴにし、タイトルバーを暗い色にする（Windows）。"""
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    hwnd = 0
    for _ in range(50):
        hwnd = user32.FindWindowW(None, TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        return
    # Windows 10/11 の白いタイトルバーが暗い画面から浮いて見えるので、ダークモードのタイトルバーにする
    try:
        dark = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE（古い Windows 10 は 19）
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(dark), ctypes.sizeof(dark)) == 0:
                break
    except Exception:
        pass
    if not ICON.exists():
        return
    IMAGE_ICON, LR_LOADFROMFILE, WM_SETICON = 1, 0x10, 0x80
    for size, which in ((16, 0), (32, 1)):
        h = user32.LoadImageW(None, str(ICON), IMAGE_ICON, size, size, LR_LOADFROMFILE)
        if h:
            user32.SendMessageW(hwnd, WM_SETICON, which, h)


def open_in_browser(reason: str) -> None:
    logging.warning("ブラウザ版で起動します: %s", reason)
    if server_running():
        webbrowser.open(URL)
        return
    import uvicorn

    threading.Timer(1.5, lambda: webbrowser.open(URL)).start()
    uvicorn.run("hamoru.server:app", host=HOST, port=PORT, log_level="warning")


def main() -> None:
    _setup_logging()
    os.chdir(ROOT)
    _set_app_id()
    try:
        import webview
    except Exception as e:  # pywebview が入っていない
        open_in_browser(f"pywebview を読み込めません: {e}")
        return

    server = None
    if server_running():
        logging.info("サーバーはすでに起動しています。ウィンドウだけ開きます")
    elif port_in_use():
        raise SystemExit(f"ポート {PORT} を別のアプリが使っています")
    else:
        server = Server()
        server.start()

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # GitHub や /live は普段のブラウザで開く
    webview.create_window(TITLE, URL, width=1360, height=860, min_size=(1100, 700), background_color="#0e131e",
                          text_select=True)
    try:
        webview.start(_set_window_icon, private_mode=False, storage_path=str(ROOT / "data" / "webview"))
    except Exception as e:  # WebView2 ランタイムがないなど
        logging.exception("webview")
        if server:
            server.stop()
        open_in_browser(f"アプリ画面を開けません: {e}")
        return
    if server:
        server.stop()
    logging.info("終了しました")


if __name__ == "__main__":
    main()
