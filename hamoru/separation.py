"""ローカル音源分離。

分離モードは3種類:
  harmony  ハモリ残し   … カラオケモデルでメインボーカルだけを抜く。伴奏にハモリが残る（既定）
  inst     完全インスト … ボーカルモデルで声をすべて抜く。ハモリがきれいに消えない曲向け
  three    3トラック    … 上の2つを組み合わせ、メイン / ハモリ / 伴奏 を別トラックにする。
                          再生中にハモリだけをオン・オフできる（Hamoru 独自機能）

重いモデル推論は別プロセス（worker）で実行する。GPU メモリを確実に解放でき、
CPU / GPU の切り替えも環境変数で確実に効かせられるため。
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from . import library
from .config import MAX_DURATION_SEC, MODEL_PRESETS, MODELS_DIR, PROJECT_ROOT

_jobs: "queue.Queue[tuple[str, dict]]" = queue.Queue()
_worker_started = False
_start_lock = threading.Lock()


def detect_devices() -> dict:
    """利用できる推論環境を調べる（torch / onnxruntime がなければ CPU のみ）。"""
    info = {"cuda": False, "gpu_name": None, "directml": False, "cpu": True}
    try:
        import torch

        if torch.cuda.is_available():
            info["cuda"] = True
            info["gpu_name"] = torch.cuda.get_device_name(0)
    except Exception:
        pass
    try:
        import onnxruntime as ort

        providers = ort.get_available_providers()
        info["directml"] = "DmlExecutionProvider" in providers
        if "CUDAExecutionProvider" in providers:
            info["cuda"] = True
    except Exception:
        pass
    return info


def audio_duration(path: Path) -> float:
    import librosa

    return float(librosa.get_duration(path=str(path)))


def submit(track_id: str, options: dict) -> None:
    _ensure_worker()
    library.update_meta(track_id, status="queued", progress=0, step="待機中", options=options)
    _jobs.put((track_id, options))


def queue_size() -> int:
    return _jobs.qsize()


def _ensure_worker() -> None:
    global _worker_started
    with _start_lock:
        if not _worker_started:
            threading.Thread(target=_loop, daemon=True, name="hamoru-separator").start()
            _worker_started = True


def _loop() -> None:
    while True:
        track_id, options = _jobs.get()
        try:
            _run_job(track_id, options)
        except Exception as e:  # 1曲の失敗でキュー全体を止めない
            traceback.print_exc()
            try:
                library.update_meta(track_id, status="error", error=str(e), step="エラー")
            except Exception:
                pass
        finally:
            _jobs.task_done()


def _run_job(track_id: str, options: dict) -> None:
    src = library.source_path(track_id)
    if src is None:
        raise FileNotFoundError("元の音源が見つかりません")
    dur = audio_duration(src)
    if dur > MAX_DURATION_SEC:
        raise ValueError(f"曲が長すぎます（{dur/60:.1f}分）。10分以内の音源にしてください")
    library.update_meta(track_id, status="processing", progress=3, step="モデルを準備中", duration=round(dur, 2))

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"  # Windows の既定コードページによる文字化けを防ぐ（DEVLOG #12）
    if options.get("device") == "cpu":
        env["CUDA_VISIBLE_DEVICES"] = ""
    payload = json.dumps(
        {
            "source": str(src),
            "out_dir": str(library.track_dir(track_id)),
            "mode": options.get("mode", "harmony"),
            "quality": options.get("quality", "medium"),
            "models_dir": str(MODELS_DIR),
        }
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "hamoru.separate_worker", payload],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    last_error = ""
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("@@"):
            try:
                msg = json.loads(line[2:])
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "progress":
                library.update_meta(track_id, progress=msg["progress"], step=msg["step"])
            elif msg.get("type") == "engine":
                library.update_meta(track_id, engine=msg["engine"])
            elif msg.get("type") == "done":
                library.update_meta(track_id, stems=msg["stems"], timings=msg.get("timings", {}))
            elif msg.get("type") == "error":
                last_error = msg["message"]
    code = proc.wait()
    if code != 0:
        raise RuntimeError(last_error or f"分離プロセスが終了コード {code} で停止しました")

    # 分離後の伴奏からキーと BPM を推定（ボーカルがない方が精度が高い）
    library.update_meta(track_id, progress=96, step="キーとBPMを解析中")
    t0 = time.perf_counter()
    try:
        from .analysis import analyze_file

        res = analyze_file(str(library.stem_path(track_id, "inst")))
        library.update_meta(track_id, key=res.to_dict())
    except Exception as e:
        library.update_meta(track_id, key=None, key_error=str(e))
    meta = library.read_meta(track_id)
    timings = dict(meta.get("timings") or {})
    timings["analysis"] = round(time.perf_counter() - t0, 1)
    library.update_meta(track_id, timings=timings)
    library.update_meta(track_id, status="done", progress=100, step="完了")


def preset_models(quality: str) -> dict[str, str]:
    return MODEL_PRESETS.get(quality, MODEL_PRESETS["medium"])
