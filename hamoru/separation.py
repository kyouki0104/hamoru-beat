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

一時停止は worker のプロセスをそのまま凍らせる（続きから再開できる）。やめるときは worker を止める（DEVLOG #90）。
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from . import dml, library
from .config import MAX_DURATION_SEC, MODEL_PRESETS, MODELS_DIR, PROJECT_ROOT

_jobs: "queue.Queue[tuple[str, dict]]" = queue.Queue()
IDLE_SECONDS = 10 * 60  # この時間だれも分離しなければ worker を止めて GPU メモリを返す
_worker_started = False
_start_lock = threading.Lock()
_running = threading.Event()  # 下りている間は一時停止
_running.set()
_ctl = threading.RLock()  # 一時停止・取り消しと、worker への仕事の受け渡しが重ならないように
_current: str | None = None  # いま処理している曲
_cancelled: set[str] = set()
INTERRUPTED = "前回、途中でアプリが閉じられたため止まっています"


class Cancelled(Exception):
    """利用者が分離をやめた。"""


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


def resolve(device: str) -> str:
    """実際に使う装置：auto（NVIDIA、なければ CPU）/ dml（AMD）/ cpu。"""
    if device == "cpu":
        return "cpu"
    if dml.usable() and (device == "dml" or not detect_devices()["cuda"]):
        return "dml"
    return "auto"


def audio_duration(path: Path) -> float:
    import librosa

    return float(librosa.get_duration(path=str(path)))


def submit(track_id: str, options: dict) -> None:
    _ensure_worker()
    _cancelled.discard(track_id)
    library.update_meta(track_id, status="queued", progress=0, step="待機中", options=options, error=None)
    _jobs.put((track_id, options))


def queue_size() -> int:
    return _jobs.qsize()


def state() -> dict:
    return {"paused": not _running.is_set(), "current": _current, "waiting": _jobs.qsize()}


def pause() -> dict:
    """いまの曲を凍らせ、次の曲も始めない。GPU の計算は止まるが、メモリは持ったまま。"""
    with _ctl:
        if _current and _worker is not None:
            _worker.freeze(True)
        _running.clear()
    return state()


def resume() -> dict:
    with _ctl:
        if _worker is not None:
            _worker.freeze(False)
        _running.set()
    return state()


def cancel(track_id: str) -> None:
    """待っている曲は飛ばし、処理中の曲は worker ごと止める。ほかの曲はそのまま続く。"""
    with _ctl:
        try:
            if library.read_meta(track_id).get("status") not in ("queued", "processing"):
                return
        except (OSError, ValueError):
            return
        _cancelled.add(track_id)
        if track_id == _current and _worker is not None:
            _worker.kill()


def _check(track_id: str) -> None:
    if track_id in _cancelled:
        raise Cancelled


def retry(track_id: str) -> None:
    meta = library.read_meta(track_id)
    if meta.get("status") != "error":
        raise ValueError("やり直せるのは、失敗した曲だけです")
    if library.source_path(track_id) is None:
        raise ValueError("元の音源が見つかりません")
    submit(track_id, meta.get("options") or {})


def recover() -> None:
    """起動したとき、前回の途中で止まった曲を片づける。分離が済んでいればキーと BPM だけ調べて完了にする。"""
    for m in library.list_tracks():
        if m.get("status") not in ("queued", "processing"):
            continue
        stems = m.get("stems") or []
        if stems and all(library.stem_path(m["id"], s).exists() for s in stems):
            _ensure_worker()
            _jobs.put((m["id"], {"finish_only": True}))
        else:
            library.update_meta(m["id"], status="error", error=INTERRUPTED, step="エラー")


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
        self.pid: int | None = None  # 実際に計算しているプロセス（venv の python.exe は中継役なので別の番号になる）
        self.frozen = False
        self._job = None
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"  # Windows の既定コードページによる文字化けを防ぐ（DEVLOG #12）
        if device == "cpu":
            env["CUDA_VISIBLE_DEVICES"] = "-1"  # Windows では空の値だと無視される（#125）
        elif device == "dml":
            env.update(dml.worker_env())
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
        self.tie(self.proc.pid)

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

    def tie(self, pid: int) -> None:
        """アプリが強制終了されても、worker だけが残って GPU メモリを持ち続けないようにする。"""
        try:
            self._job = _tie_to_app(pid, self._job)
        except Exception:
            pass  # できなくても分離そのものには影響しない

    def freeze(self, on: bool) -> None:
        if self.pid is None or on == self.frozen or not self.alive():
            return
        _suspend(self.pid, on)
        self.frozen = on

    def kill(self) -> None:
        self.proc.kill()
        if self.pid and self.pid != self.proc.pid:
            _terminate(self.pid)

    def close(self) -> None:
        if self.frozen:  # 凍ったままでは自分で終われない
            self.kill()
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=15)
        except Exception:
            self.kill()


def _open_process(access: int, pid: int):  # noqa: ANN202
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k, k.OpenProcess(access, False, pid)


_app_job = None


def _tie_to_app(pid: int, tied=None):  # noqa: ANN001, ANN202
    """Windows のジョブに入れる。アプリが終わるとジョブが閉じ、中のプロセスも終わる。"""
    global _app_job
    if os.name != "nt":
        return None
    import ctypes

    k, h = _open_process(0x0101, pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    if not h:
        return tied
    try:
        if _app_job is None:
            k.CreateJobObjectW.restype = ctypes.c_void_p
            job = k.CreateJobObjectW(None, None)
            info = (ctypes.c_ubyte * (144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112))()
            ctypes.c_uint32.from_buffer(info, 16).value = 0x2000  # LimitFlags = KILL_ON_JOB_CLOSE
            k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
            if not k.SetInformationJobObject(job, 9, info, len(info)):  # JobObjectExtendedLimitInformation
                return tied
            _app_job = job
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k.AssignProcessToJobObject(_app_job, h)
    finally:
        k.CloseHandle(h)
    return _app_job


def _suspend(pid: int, on: bool) -> None:
    if os.name != "nt":
        import signal

        os.kill(pid, signal.SIGSTOP if on else signal.SIGCONT)
        return
    import ctypes

    k, h = _open_process(0x0800, pid)  # PROCESS_SUSPEND_RESUME
    if not h:
        raise RuntimeError("分離プロセスを一時停止できませんでした")
    try:
        nt = ctypes.WinDLL("ntdll")
        fn = nt.NtSuspendProcess if on else nt.NtResumeProcess
        fn.argtypes = [ctypes.c_void_p]
        if fn(h) != 0:
            raise RuntimeError("分離プロセスを一時停止できませんでした")
    finally:
        k.CloseHandle(h)


def _terminate(pid: int) -> None:
    try:
        if os.name != "nt":
            os.kill(pid, 9)
            return
        import ctypes

        k, h = _open_process(0x0001, pid)  # PROCESS_TERMINATE
        if h:
            k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            k.TerminateProcess(h, 1)
            k.CloseHandle(h)
    except OSError:
        pass


def _no_window() -> dict:
    """Windows で、アプリ画面から起動したときに黒いコンソール窓が出ないようにする。"""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


_worker: WorkerProcess | None = None
_reader = None


def _get_worker(device: str) -> WorkerProcess:
    global _worker, _reader
    want = resolve(device)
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
        _worker.pid = first.get("pid")
        if _worker.pid:
            _worker.tie(_worker.pid)
    return _worker


def stop_worker() -> None:
    global _worker
    w, _worker = _worker, None
    if w is not None:
        if _current:  # 分離の途中でアプリを閉じた。終わるのを待たない（次の起動で recover が片づける）
            w.kill()
        w.close()


def _loop() -> None:
    global _current
    while True:
        try:
            track_id, options = _jobs.get(timeout=IDLE_SECONDS)
        except queue.Empty:
            stop_worker()  # しばらく使われていないので GPU メモリを返す
            continue
        try:
            _running.wait()
            with _ctl:
                _check(track_id)
                _current = track_id
            if options.get("finish_only"):
                _finish(track_id)
            else:
                _run_job(track_id, options)
        except Cancelled:
            _drop(track_id, options)  # 消すときに使用中だったファイルの残りも片づける
        except Exception as e:  # 1曲の失敗でキュー全体を止めない
            if track_id in _cancelled:
                stop_worker()  # 止めた worker が完全に終わるのを待ってから消す
                _drop(track_id, options)
                continue
            traceback.print_exc()
            try:
                if options.get("again"):  # もとの曲は、そのまま歌えるように戻す
                    library.update_meta(track_id, status="done", progress=100, step="完了", sep_error=str(e))
                else:
                    library.update_meta(track_id, status="error", error=str(e), step="エラー")
            except Exception:
                pass
        finally:
            with _ctl:
                _current = None
                _cancelled.discard(track_id)
            _jobs.task_done()


def _drop(track_id: str, options: dict) -> None:
    if options.get("again"):  # 取り込み済みの曲を分けている途中でやめた。曲は消さない
        try:
            library.update_meta(track_id, status="done", progress=100, step="完了")
        except (OSError, ValueError):
            pass
    else:
        library.delete_track(track_id)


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

    _check(track_id)
    worker = _get_worker(options.get("device", "auto"))
    while True:  # 準備の間に一時停止されていたら、再開を待つ
        _running.wait()
        with _ctl:
            _check(track_id)
            if not _running.is_set():
                continue
            worker.send({
                "job": track_id,
                "source": str(src),
                "out_dir": str(library.track_dir(track_id)),
                "mode": options.get("mode", "harmony"),
                "quality": options.get("quality", "medium"),
            })
            break
    finished = False
    for msg in _reader:
        kind = msg.get("type")
        if kind == "progress":
            library.update_meta(track_id, progress=msg["progress"], step=msg["step"])
        elif kind == "engine":
            library.update_meta(track_id, engine=msg["engine"])
        elif kind == "done":
            library.update_meta(track_id, stems=msg["stems"], timings=msg.get("timings", {}), worker_reused=reused, raw=False)
            finished = True
            break
        elif kind == "error":
            raise RuntimeError(msg.get("message") or "分離に失敗しました")
    if not finished and worker.device == "dml" and track_id not in _cancelled:
        # AMD のドライバーごと落ちると、プロセスの中では受け止められない。CPU で 1 度だけやり直す（#125）
        logging.getLogger("hamoru").error("DirectML の分離プロセスが落ちたため、CPU でやり直します")
        worker.close()
        return _run_job(track_id, {**options, "device": "cpu"})
    if not finished:
        stop_worker()
        raise RuntimeError("分離プロセスが途中で終了しました（data/logs/separation.log を確認してください）")

    _finish(track_id)


def _finish(track_id: str) -> None:
    """分離後の伴奏からキーと BPM を推定（ボーカルがない方が精度が高い）して、完了にする。"""
    _check(track_id)
    library.update_meta(track_id, progress=96, step="キーとBPMを解析中")
    t0 = time.perf_counter()
    try:
        from .analysis import analyze_file

        res = analyze_file(str(library.stem_path(track_id, "inst")))
        library.update_meta(track_id, key=res.to_dict())
    except Exception as e:
        library.update_meta(track_id, key=None, key_error=str(e))
    _check(track_id)
    meta = library.read_meta(track_id)
    opts = meta.get("options") or {}
    if opts.get("level"):
        from .extras import level_stems

        level_stems(track_id)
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
    if opts.get("export"):
        from .extras import export_stems

        try:
            library.update_meta(track_id, exported=export_stems(track_id, opts["export"]))
        except OSError as e:
            library.update_meta(track_id, export_error=str(e)[:200])
            return  # 書き出せなかったときは、曲庫から消さない
        if not opts.get("keep", True):
            library.delete_track(track_id)


def preset_models(quality: str) -> dict[str, str]:
    return MODEL_PRESETS.get(quality, MODEL_PRESETS["medium"])
