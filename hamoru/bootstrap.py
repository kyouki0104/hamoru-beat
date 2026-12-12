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
def pip(*args: str) -> None:
    cmd = [sys.executable, "-m", "pip", *args, "--disable-pip-version-check", "--no-warn-script-location"]
    for attempt in (1, 2):  # ネットワークが一瞬切れることがあるので 1 回だけやり直す
        if subprocess.call(cmd) == 0:
            return
        if attempt == 1:
            say("  うまくいかなかったので、もう一度試します… / 失败了，正在重试…")
            time.sleep(3)
    raise RuntimeError("pip " + " ".join(args[:3]))


def ensure_pip() -> None:
    try:
        import pip  # noqa: F401
        return
    except ImportError:
        pass
    if not GET_PIP.exists():
        raise RuntimeError("get-pip.py が見つかりません")
    if subprocess.call([sys.executable, str(GET_PIP), "--no-warn-script-location"]) != 0:
        raise RuntimeError("pip の準備")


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


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    _console_utf8()
    want_ai, repair = "--ai" in argv, "--repair" in argv
    total = 4 + (1 if want_ai else 0)
    say("=" * 60)
    say("  Hamoru Beat  部品の準備 / 正在准备组件")
    say("  インターネットから部品をダウンロードします（GPU 版で 2〜3GB）。")
    say("  需要从网络下载组件（GPU 版约 2～3GB），请保持联网，不要关闭此窗口。")
    say("=" * 60)
    try:
        step(1, total, "パソコンを調べています", "正在检查电脑")
        gpu, name = has_nvidia_gpu()
        mode = "gpu" if gpu else "cpu"
        say(f"  → {'NVIDIA GPU：' + name + '（GPU 版を入れます / 安装 GPU 版）' if gpu else 'NVIDIA GPU なし（CPU 版を入れます / 没有 NVIDIA 显卡，安装 CPU 版）'}")
        write_status(state="installing", mode=mode, gpu=name)

        step(2, total, "pip を準備しています", "正在准备 pip")
        ensure_pip()

        step(3, total, "PyTorch を入れています（いちばん大きい部品です）", "正在安装 PyTorch（最大的组件，需要一些时间）")
        if torch_ok(mode) and not repair:
            say("  → すでに入っています / 已安装，跳过")
        else:
            pip("install", "torch", "--index-url", TORCH_INDEX[mode])

        step(4, total, "分離エンジン・画面などの部品を入れています", "正在安装分离引擎和界面组件")
        pip("install", *requirements_for(mode, ROOT / "requirements.txt"))

        if want_ai:
            step(5, total, "AI で歌詞の時間を合わせる部品を入れています（約 1GB）", "正在安装 AI 歌词对时间组件（约 1GB）")
            if subprocess.call([sys.executable, "-m", "hamoru.setup_ai"]) != 0:
                say("  ⚠ AI の部品は入りませんでした。あとで「Hamoru Beat の修復」から入れ直せます。")
                say("    AI 组件安装失败，之后可以用开始菜单里的「Hamoru Beat の修復」重新安装。")

        write_status(state="ok", mode=mode, gpu=name, python=sys.version.split()[0])
        say()
        say("完了しました。Hamoru Beat を開けます。 / 完成！现在可以打开 Hamoru Beat 了。")
        return 0
    except Exception as e:  # noqa: BLE001 — 何が起きても、次にどうするかを伝える
        write_status(state="failed", error=str(e)[:300])
        say()
        say(f"✖ うまくいきませんでした：{e}")
        say("  インターネットの接続を確かめてから、スタートメニューの「Hamoru Beat の修復」を実行してください。")
        say("  安装失败。请检查网络后，运行开始菜单里的「Hamoru Beat の修復」。")
        return 1
    finally:
        if "--no-pause" not in argv and sys.stdin and sys.stdin.isatty():
            try:
                input("\nEnter キーで閉じます / 按 Enter 关闭 ")
            except EOFError:
                pass


if __name__ == "__main__":
    sys.exit(main())
