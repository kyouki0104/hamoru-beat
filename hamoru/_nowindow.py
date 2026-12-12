"""Windows で黒い cmd の窓が出ないようにする（v1.4・DEVLOG #69）。

アプリは pythonw（コンソールなし）で動くため、その中から ffmpeg などのコマンドを呼ぶと
Windows が毎回新しいコンソール窓を開いてしまう（分離のときに一瞬黒い窓が出る原因）。
自分のコードだけでなく audio-separator など使っているライブラリが呼ぶものにも効くよう、
subprocess.Popen に「窓を作らない」（CREATE_NO_WINDOW）を付ける。
ただし install-*.bat のように、見えているコンソールから動かしたときは今までどおり表示する。
"""
from __future__ import annotations

import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_CONSOLE = 0x00000010
_installed = False


def _console_visible() -> bool:
    try:
        import ctypes
        k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
        hwnd = k32.GetConsoleWindow()
        return bool(hwnd) and bool(u32.IsWindowVisible(hwnd))
    except Exception:
        return False


def add_flag(flags: int) -> int:
    """新しいコンソールを明示したとき以外は CREATE_NO_WINDOW を足す。"""
    if flags & CREATE_NEW_CONSOLE:
        return flags
    return flags | CREATE_NO_WINDOW


def install() -> None:
    global _installed
    if _installed or sys.platform != "win32" or _console_visible():
        return
    original = subprocess.Popen.__init__

    def __init__(self, *args, **kwargs):
        if len(args) < 14:  # creationflags を位置で渡されたときはそのまま
            kwargs["creationflags"] = add_flag(kwargs.get("creationflags", 0) or 0)
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = __init__
    _installed = True
