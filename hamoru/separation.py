"""ローカル音源分離。

分離モードは3種類:
  harmony  ハモリ残し   … カラオケモデルでメインボーカルだけを抜く。伴奏にハモリが残る（既定）
  inst     完全インスト … ボーカルモデルで声をすべて抜く。ハモリがきれいに消えない曲向け
  three    3トラック    … 上の2つを組み合わせ、メイン / ハモリ / 伴奏 を別トラックにする。
                          再生中にハモリだけをオン・オフできる（Hamoru 独自機能）

重いモデル推論は別プロセス（worker）で実行する。GPU メモリを確実に解放でき、
CPU / GPU の切り替えも環境変数で確実に効かせられるため。

v1.1 から worker は常駐し、読み込んだモデルを次の曲でも使い回す（DEVLOG #13）。
しばらく使われないと worker を終了して GPU メモリを返す。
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
IDLE_SECONDS = 10 * 60  # この時間だれも分離しなければ worker を止めて GPU メモリを返す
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


class WorkerProcess:
    """常駐する分離ワーカー。1行1曲の JSON を送り、"@@{json}" の進捗を読む。"""

    def __init__(self, device: str):
        self.device = device
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"  # Windows の既定コードページによる文字化けを防ぐ（DEVLOG #12）
        if device == "cpu":
            env["CUDA_VISIBLE_DEVICES"] = ""
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "hamoru.separate_worker", "--serve", str(MODELS_DIR)],
            cwd=str(PROJECT_ROOT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **_no_window(),
        )

    def alive(self) -> bool:
        return self.proc.poll() is None

    def messages(self):
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            line = line.strip()
            if line.startswith("@@"):
                try:
                    yield json.loads(line[2:])
                except json.JSONDecodeError:
                    continue

    def send(self, job: dict) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(job, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=15)
        except Exception:
            self.proc.kill()


def _no_window() -> dict:
    """Windows で、アプリ画面から起動したときに黒いコンソール窓が出ないようにする。"""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


_worker: WorkerProcess | None = None
_reader = None


def _get_worker(device: str) -> WorkerProcess:
    global _worker, _reader
    want = "cpu" if device == "cpu" else "auto"
    if _worker is not None and (not _worker.alive() or _worker.device != want):
        _worker.close()
        _worker = None
    if _worker is None:
        _worker = WorkerProcess(want)
        _reader = _worker.messages()
        first = next(_reader, None)
        if not first or first.get("type") != "ready":
            _worker.close()
            _worker = None
            raise RuntimeError("分離プロセスを起動できませんでした（data/logs/separation.log を確認してください）")
    return _worker


def stop_worker() -> None:
    global _worker
    if _worker is not None:
        _worker.close()
        _worker = None


def _loop() -> None:
    while True:
        try:
            track_id, options = _jobs.get(timeout=IDLE_SECONDS)
        except queue.Empty:
            stop_worker()  # しばらく使われていないので GPU メモリを返す
            continue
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
    reused = _worker is not None and _worker.alive()
    library.update_meta(track_id, status="processing", progress=3,
                        step="分離を準備中" if reused else "モデルを準備中（初回だけ時間がかかります）", duration=round(dur, 2))

    worker = _get_worker(options.get("device", "auto"))
    worker.send({
        "job": track_id,
        "source": str(src),
        "out_dir": str(library.track_dir(track_id)),
        "mode": options.get("mode", "harmony"),
        "quality": options.get("quality", "medium"),
    })
    finished = False
    for msg in _reader:
        kind = msg.get("type")
        if kind == "progress":
            library.update_meta(track_id, progress=msg["progress"], step=msg["step"])
        elif kind == "engine":
            library.update_meta(track_id, engine=msg["engine"])
        elif kind == "done":
            library.update_meta(track_id, stems=msg["stems"], timings=msg.get("timings", {}), worker_reused=reused)
            finished = True
            break
        elif kind == "error":
            raise RuntimeError(msg.get("message") or "分離に失敗しました")
    if not finished:
        stop_worker()
        raise RuntimeError("分離プロセスが途中で終了しました（data/logs/separation.log を確認してください）")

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
    # v1.3：曲名から歌詞とジャケットを探し、迷わず決められるときだけ自動で付ける（DEVLOG #48）
    try:
        from .autofill import auto_fill

        auto_fill(track_id)
    except Exception as e:
        library.update_meta(track_id, match={"status": "error", "error": str(e)[:200]})


def preset_models(quality: str) -> dict[str, str]:
    return MODEL_PRESETS.get(quality, MODEL_PRESETS["medium"])
