"""セットアップ画面（v1.5・DEVLOG #75）。インストーラーの最後に、黒い窓の代わりに開く。

    python\\pythonw.exe -m hamoru.setup_ui --lang ja [--ai] [--repair] [--update]

画面は web/setup.html（アプリと同じデザイン）。部品の準備そのものは hamoru.bootstrap.Runner が行い、
進み具合をこの画面に流す。pywebview が使えないとき（WebView2 がないなど）は、今までの黒い窓で準備する。
--update はアプリ内の「今すぐ更新」から来たとき：自動で始め、うまくいけば自動で閉じる（アプリはインストーラーが開き直す）。
"""
from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

from .bootstrap import ROOT, Runner

PAGE = ROOT / "web" / "setup.html"


class Api:
    """画面（JavaScript）から呼ぶ関数。window.pywebview.api.xxx() で呼ばれる。"""

    def __init__(self, args: list[str]):
        self._args = args
        self._events: list[dict] = []
        self._lock = threading.Lock()
        self._running = False
        self._finished = None  # None / True / False
        self._window = None

    # ---- 画面から ----
    def config(self) -> dict:
        lang = next((self._args[i + 1] for i, a in enumerate(self._args) if a == "--lang" and i + 1 < len(self._args)), "ja")
        return {"lang": {"japanese": "ja", "ja": "ja", "en": "en", "english": "en", "zh": "zh", "chinese": "zh"}.get(lang.lower(), "ja"),
                "ai": "--ai" in self._args, "update": "--update" in self._args}

    def start(self, ai: bool = False) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running, self._finished = True, None
            self._events.clear()
        threading.Thread(target=self._work, args=(bool(ai),), daemon=True).start()
        return True

    def poll(self, since: int = 0) -> dict:
        with self._lock:
            return {"events": self._events[since:], "next": len(self._events), "running": self._running, "finished": self._finished}

    def open_app(self) -> None:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        exe = pyw if pyw.exists() else Path(sys.executable)
        subprocess.Popen([str(exe), str(ROOT / "app.py")], cwd=str(ROOT), close_fds=True)
        self.close()

    def minimize(self) -> None:
        if self._window:
            self._window.minimize()

    def close(self) -> None:
        if self._window:
            self._window.destroy()

    # ---- 裏で ----
    def _emit(self, ev: dict) -> None:
        with self._lock:
            self._events.append(ev)
            if len(self._events) > 20000:  # pip の進み具合は量が多いので古いものは捨てる
                del self._events[:5000]

    def _work(self, ai: bool) -> None:
        ok = Runner(self._emit, want_ai=ai, repair="--repair" in self._args).run()
        with self._lock:
            self._running, self._finished = False, ok


def _fallback_console(args: list[str]) -> int:
    """pywebview が使えないときは、黒い窓（コンソール）で準備する。"""
    py = Path(sys.executable).with_name("python.exe")
    cmd = [str(py if py.exists() else sys.executable), "-m", "hamoru.bootstrap", *[a for a in args if a in ("--ai", "--repair")]]
    flags = 0x00000010 if sys.platform == "win32" else 0  # CREATE_NEW_CONSOLE
    return subprocess.call(cmd, cwd=str(ROOT), creationflags=flags)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        import webview
    except Exception:
        return _fallback_console(args)
    api = Api(args)
    try:
        # インストーラーの窓と同じ大きさ・同じ場所（画面の真ん中）に、枠なしで開く（上のバーは setup.html が描く）
        window = webview.create_window("Hamoru Beat", str(PAGE), js_api=api, width=760, height=480,
                                       resizable=False, frameless=True, easy_drag=False, background_color="#101217")
        api._window = window
        webview.start(private_mode=True)
    except Exception:
        if api._finished is None and not api._running:
            return _fallback_console(args)
    return 0 if api._finished else 1


if __name__ == "__main__":
    sys.exit(main())
