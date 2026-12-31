"""AMD の GPU で分離する（DirectML・DEVLOG #125）。

onnxruntime-directml は onnxruntime-gpu と同じ名前のフォルダーに入るので、いまの環境に混ぜると NVIDIA 用が壊れる。
別のフォルダー（data/runtime）に入れ、分離のプロセスが DirectML を使うときだけ先に読む。
torch-directml は新しい PyTorch で動かないので使わない。そのため RoFormer ではなく MDX-Net（ONNX）で分離する。
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

from . import config

log = logging.getLogger("hamoru.dml")
VERSION = "1.24.4"
AMD = 0x1002
state: dict[str, Any] = {"running": False, "error": ""}
_lock = threading.Lock()
_gpu: dict[str, Any] | None | bool = False  # False はまだ調べていない


def folder() -> Path:
    return config.DATA_DIR / "runtime" / f"directml-{VERSION}"


def ready() -> bool:
    return (folder() / "onnxruntime" / "__init__.py").exists()


class _Desc(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar * 128), ("vendor", ctypes.c_uint), ("dev", ctypes.c_uint), ("sub", ctypes.c_uint),
                ("rev", ctypes.c_uint), ("vram", ctypes.c_size_t), ("sysmem", ctypes.c_size_t), ("shared", ctypes.c_size_t),
                ("luid", ctypes.c_longlong), ("flags", ctypes.c_uint)]


def adapters() -> list[dict[str, Any]]:
    """GPU の一覧。順番は DirectML の device_id と同じ（DXGI の順）。"""
    if sys.platform != "win32":
        return []

    def call(obj: ctypes.c_void_p, n: int, types: tuple, *args: Any) -> int:
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[n])(obj, *args)

    out: list[dict[str, Any]] = []
    try:
        iid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
        fac = ctypes.c_void_p()
        if ctypes.WinDLL("dxgi").CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(fac)) < 0:
            return []
        try:
            for i in range(16):
                a = ctypes.c_void_p()
                if call(fac, 12, (ctypes.c_uint, ctypes.c_void_p), i, ctypes.byref(a)) < 0:  # EnumAdapters1
                    break
                d = _Desc()
                ok = call(a, 10, (ctypes.c_void_p,), ctypes.byref(d)) >= 0  # GetDesc1
                call(a, 2, ())  # Release
                if ok and not d.flags & 2:  # 2 はソフトウェアの描画
                    out.append({"id": i, "name": d.name.strip(), "vendor": d.vendor, "vram": d.vram})
        finally:
            call(fac, 2, ())
    except (OSError, AttributeError, ValueError):
        log.exception("GPU の一覧")
    return out


def gpu() -> dict[str, Any] | None:
    """使う AMD の GPU。いくつもあれば、メモリのいちばん多いもの。

    HAMORU_DML_ANY=1 は開発用：AMD のない PC でも、ほかの会社の GPU で同じ道を通して確かめる。
    """
    global _gpu
    if _gpu is False:
        every = os.environ.get("HAMORU_DML_ANY") == "1"
        _gpu = max((a for a in adapters() if every or a["vendor"] == AMD), key=lambda a: a["vram"], default=None)
    return _gpu  # type: ignore[return-value]


def usable() -> bool:
    return ready() and gpu() is not None


def status() -> dict[str, Any]:
    g = gpu()
    return {"gpu": g["name"] if g else "", "ready": ready(), **state}


def worker_env() -> dict[str, str]:
    g = gpu()
    return {"HAMORU_DML": str(folder()), "HAMORU_DML_ID": str(g["id"] if g else 0)}


def install() -> dict[str, Any]:
    if gpu() is None:
        raise ValueError("AMD の GPU が見つかりません")
    with _lock:
        if ready() or state["running"]:
            return status()
        state.update(running=True, error="")
    threading.Thread(target=_install, daemon=True, name="hamoru-dml").start()
    return status()


def _install() -> None:
    dest = folder()
    tmp = dest.with_name(dest.name + ".part")
    try:
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--only-binary", ":all:", "--disable-pip-version-check",
                            "--target", str(tmp), f"onnxruntime-directml=={VERSION}"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
        if r.returncode:
            raise RuntimeError(r.stderr[-800:])
        code = "import sys;sys.path.insert(0,sys.argv[1]);import onnxruntime as o;sys.exit('DmlExecutionProvider' not in o.get_available_providers())"
        r = subprocess.run([sys.executable, "-c", code, str(tmp)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        if r.returncode:
            raise RuntimeError(r.stderr[-800:] or "DirectML が使えません")
        tmp.replace(dest)
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        log.error("DirectML の部品: %s", e)
        shutil.rmtree(tmp, ignore_errors=True)
        state["error"] = "AMD 用の部品を入れられませんでした。ネットワークを確かめて、もう一度試してください"
    finally:
        state["running"] = False
