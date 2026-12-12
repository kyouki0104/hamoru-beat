"""インストーラーから呼ばれる「部品の準備」（v1.5・DEVLOG #72）。

安装包（HamoruBeat-Setup-x.y.z.exe）にはアプリ本体と Python だけを入れ、
大きな部品（PyTorch・分離エンジンなど、GPU 版で 2〜3GB）はここでダウンロードして入れる。

    python\\python.exe -m hamoru.bootstrap            … 通常（インストールの最後に自動で実行）
    python\\python.exe -m hamoru.bootstrap --ai       … AI で歌詞の時間合わせの部品も入れる
    python\\python.exe -m hamoru.bootstrap --repair   … 「Hamoru Beat の修復」：もう一度入れ直す

標準ライブラリだけで動くように書いている（この時点ではまだ何も入っていないため）。
NVIDIA の GPU があれば GPU 版の PyTorch、なければ CPU 版を選ぶ。
結果は data/install.json に残し、アプリの「設定 → 処理環境」から確認できる。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("HAMORU_HOME", ROOT / "data"))
STATUS = DATA / "install.json"
GET_PIP = ROOT / "installer" / "get-pip.py"
TORCH_INDEX = {
    "gpu": "https://download.pytorch.org/whl/cu126",
    "cpu": "https://download.pytorch.org/whl/cpu",
}


# ---------- 表示 ----------
def _console_utf8() -> None:
    """日本語・中国語の Windows でも文字化けしないように、コンソールを UTF-8 にする。"""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:
            pass
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def say(msg: str = "") -> None:
    print(msg, flush=True)


def step(n: int, total: int, ja: str, zh: str) -> None:
    say()
    say(f"[{n}/{total}] {ja}")
    say(f"      {zh}")


# ---------- 判定 ----------
def has_nvidia_gpu() -> tuple[bool, str]:
    """nvidia-smi で NVIDIA の GPU があるかを調べる（ドライバーが入っていれば使える）。"""
    exe = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    if not Path(exe).exists() and not shutil.which("nvidia-smi"):
        return False, ""
    try:
        out = subprocess.run([exe, "--query-gpu=name", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=20)
        name = out.stdout.strip().splitlines()[0].strip() if out.returncode == 0 and out.stdout.strip() else ""
        return bool(name), name
    except (OSError, subprocess.SubprocessError, IndexError):
        return False, ""


def requirements_for(mode: str, src: Path) -> list[str]:
    """requirements.txt を読み、CPU のときは分離エンジンを CPU 版にする。コメントと空行は除く。"""
    out = []
    for line in src.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if mode == "cpu":
            line = line.replace("audio-separator[gpu]", "audio-separator[cpu]")
        out.append(line)
    return out


# ---------- 実行 ----------
_PROGRESS = re.compile(r"Progress (\d+) of (\d+)")
_DOWNLOADING = re.compile(r"Downloading (\S+?)(?:-\d[^\s]*)?\.(?:whl|tar\.gz)(?: \(([^)]+)\))?")


class Runner:
    """準備の手順を進め、進み具合を on_event に知らせる（黒い窓・セットアップ画面の両方から使う）。

    on_event に渡すもの：
      {"type": "step", "n": 1, "total": 4, "key": "check"}
      {"type": "info", "key": "gpu", "value": "NVIDIA GeForce RTX 2060"}
      {"type": "download", "name": "torch", "size": "2.4 GB"}
      {"type": "progress", "done": 123, "total": 456}
      {"type": "log", "line": "..."}
      {"type": "done", "ok": True} / {"type": "done", "ok": False, "error": "..."}
    """

    STEPS = ["check", "pip", "torch", "deps", "ai"]

    def __init__(self, on_event, want_ai: bool = False, repair: bool = False):
        self.emit = on_event
        self.want_ai = want_ai
        self.repair = repair

    def _run(self, cmd: list[str]) -> int:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
        assert p.stdout is not None
        for line in p.stdout:
            line = line.rstrip()
            if not line:
                continue
            m = _PROGRESS.search(line)
            if m:
                self.emit({"type": "progress", "done": int(m.group(1)), "total": int(m.group(2))})
                continue
            m = None if ".metadata" in line else _DOWNLOADING.search(line)
            if m:
                self.emit({"type": "download", "name": m.group(1), "size": m.group(2) or ""})
            self.emit({"type": "log", "line": line[:400]})
        return p.wait()

    def pip(self, *args: str) -> None:
        cmd = [sys.executable, "-m", "pip", *args, "--disable-pip-version-check", "--no-warn-script-location", "--progress-bar", "raw"]
        for attempt in (1, 2):  # ネットワークが一瞬切れることがあるので 1 回だけやり直す
            if self._run(cmd) == 0:
                return
            if attempt == 1:
                self.emit({"type": "log", "line": "retry"})
                time.sleep(3)
        raise RuntimeError("pip " + " ".join(a for a in args[:3] if not a.startswith("http")))

    def ensure_pip(self) -> None:
        try:
            import pip  # noqa: F401
            return
        except ImportError:
            pass
        if not GET_PIP.exists():
            raise RuntimeError("get-pip.py が見つかりません")
        if self._run([sys.executable, str(GET_PIP), "--no-warn-script-location"]) != 0:
            raise RuntimeError("pip の準備")

    def run(self) -> bool:
        total = 4 + (1 if self.want_ai else 0)
        try:
            self.emit({"type": "step", "n": 1, "total": total, "key": "check"})
            gpu, name = has_nvidia_gpu()
            mode = "gpu" if gpu else "cpu"
            self.emit({"type": "info", "key": "gpu", "value": name if gpu else ""})
            write_status(state="installing", mode=mode, gpu=name)

            self.emit({"type": "step", "n": 2, "total": total, "key": "pip"})
            self.ensure_pip()

            self.emit({"type": "step", "n": 3, "total": total, "key": "torch"})
            if torch_ok(mode) and not self.repair:
                self.emit({"type": "info", "key": "skip", "value": "torch"})
            else:
                self.pip("install", "torch", "--index-url", TORCH_INDEX[mode])

            self.emit({"type": "step", "n": 4, "total": total, "key": "deps"})
            self.pip("install", *requirements_for(mode, ROOT / "requirements.txt"))

            if self.want_ai:
                self.emit({"type": "step", "n": 5, "total": total, "key": "ai"})
                if self._run([sys.executable, "-m", "hamoru.setup_ai"]) != 0:
                    self.emit({"type": "info", "key": "ai_failed", "value": ""})

            write_status(state="ok", mode=mode, gpu=name, python=sys.version.split()[0])
            self.emit({"type": "done", "ok": True})
            return True
        except Exception as e:  # noqa: BLE001 — 何が起きても、次にどうするかを伝える
            write_status(state="failed", error=str(e)[:300])
            self.emit({"type": "done", "ok": False, "error": str(e)[:300]})
            return False


def torch_ok(mode: str) -> bool:
    """すでに合う PyTorch が入っているか（修復や更新のとき、2GB をまた落とさないため）。"""
    code = "import torch,sys;sys.exit(0 if (torch.cuda.is_available() if sys.argv[1]=='gpu' else True) else 1)"
    return subprocess.call([sys.executable, "-c", code, mode], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def write_status(**kw) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    old = {}
    if STATUS.exists():
        try:
            old = json.loads(STATUS.read_text(encoding="utf-8"))
        except ValueError:
            pass
    old.update(kw, updated=time.strftime("%Y-%m-%d %H:%M:%S"))
    STATUS.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- 黒い窓（コンソール）で動かすとき ----------
_CONSOLE_TEXT = {
    "check": ("パソコンを調べています", "正在检查电脑"),
    "pip": ("pip を準備しています", "正在准备 pip"),
    "torch": ("PyTorch を入れています（いちばん大きい部品です）", "正在安装 PyTorch（最大的组件，需要一些时间）"),
    "deps": ("分離エンジン・画面などの部品を入れています", "正在安装分离引擎和界面组件"),
    "ai": ("AI で歌詞の時間を合わせる部品を入れています（約 1GB）", "正在安装 AI 歌词对时间组件（约 1GB）"),
}


def _console_event(ev: dict) -> None:
    t = ev["type"]
    if t == "step":
        ja, zh = _CONSOLE_TEXT[ev["key"]]
        step(ev["n"], ev["total"], ja, zh)
    elif t == "info" and ev["key"] == "gpu":
        say(f"  → NVIDIA GPU：{ev['value']}（GPU 版を入れます / 安装 GPU 版）" if ev["value"] else "  → NVIDIA GPU なし（CPU 版を入れます / 没有 NVIDIA 显卡，安装 CPU 版）")
    elif t == "info" and ev["key"] == "skip":
        say("  → すでに入っています / 已安装，跳过")
    elif t == "download":
        say(f"  ↓ {ev['name']} {ev['size']}")
    elif t == "progress":
        pct = ev["done"] * 100 // max(1, ev["total"])
        print(f"\r    {pct:3d}%  {ev['done'] / 1048576:7.1f} / {ev['total'] / 1048576:.1f} MB", end="", flush=True)
        if ev["done"] >= ev["total"]:
            print()
    elif t == "done":
        say()
        if ev["ok"]:
            say("完了しました。Hamoru Beat を開けます。 / 完成！现在可以打开 Hamoru Beat 了。")
        else:
            say(f"✖ うまくいきませんでした：{ev.get('error', '')}")
            say("  インターネットの接続を確かめてから、スタートメニューの「Hamoru Beat の修復」を実行してください。")
            say("  安装失败。请检查网络后，运行开始菜单里的「Hamoru Beat の修復」。")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    _console_utf8()
    say("=" * 60)
    say("  Hamoru Beat  部品の準備 / 正在准备组件")
    say("  インターネットから部品をダウンロードします（GPU 版で 2〜3GB）。")
    say("  需要从网络下载组件（GPU 版约 2～3GB），请保持联网，不要关闭此窗口。")
    say("=" * 60)
    ok = Runner(_console_event, want_ai="--ai" in argv, repair="--repair" in argv).run()
    if "--no-pause" not in argv and sys.stdin and sys.stdin.isatty():
        try:
            input("\nEnter キーで閉じます / 按 Enter 关闭 ")
        except EOFError:
            pass
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
