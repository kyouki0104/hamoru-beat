"""分離ワーカー（別プロセスで実行）。

使い方（サーバーから自動で呼ばれる）:
    python -m hamoru.separate_worker '<json>'

標準出力に "@@{json}" 形式で進捗を書き出し、親プロセスが読み取る。
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

DML = os.environ.get("HAMORU_DML", "")  # AMD 用の onnxruntime の置き場所（dml.py）。ほかより先に見つかるようにする
if DML:
    sys.path.insert(0, DML)

import numpy as np

from .config import DML_MODEL_PRESETS, GPU_MODEL_PRESETS, LOG_DIR, MODEL_PRESETS

VOCAL_WORDS = ("vocals", "karaoke", "lead")


# 中国語・日本語版 Windows では標準出力が GBK/CP932 になり、親プロセス（UTF-8 で読む）側で文字化けする（DEVLOG #12）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def emit(**msg) -> None:
    print("@@" + json.dumps(msg, ensure_ascii=False), flush=True)


def _classify(files: list[str], out: Path) -> tuple[Path, Path]:
    """出力ファイル名の "(Vocals)" などからボーカル側と伴奏側を判定する。"""
    vocal, other = None, None
    for f in files:
        p = Path(f) if Path(f).is_absolute() else out / f
        name = p.stem.lower()
        tag = name[name.rfind("(") + 1 : name.rfind(")")] if "(" in name else name
        if any(w in tag for w in VOCAL_WORDS) and "no " not in tag and "instrumental" not in tag:
            vocal = p
        else:
            other = p
    if vocal is None or other is None:
        raise RuntimeError(f"分離結果を判別できませんでした: {files}")
    return vocal, other


TIMINGS: dict[str, float] = {}


class ModelCache:
    """読み込んだモデルを使い回す（v1.1・DEVLOG #13）。

    audio-separator の Separator は1つのモデルしか持てないので、モデルごとに Separator を1つ作って保存する。
    2曲目以降はモデルの読み込み（RTX 2060 で約50秒）がなくなる。3トラックは2つのモデルを交互に使うので、最大2つまで持つ。
    """

    def __init__(self, factory, limit: int = 2):
        self.factory = factory
        self.limit = limit
        self.items: dict[str, object] = {}

    def get(self, model: str):
        if model in self.items:
            sep = self.items.pop(model)
            self.items[model] = sep  # 最近使ったものを後ろへ
            return sep, False
        while len(self.items) >= self.limit:
            old, _ = next(iter(self.items.items()))
            self.items.pop(old)
            _free_gpu()
        sep = self.factory()
        sep.load_model(model_filename=model)  # 初回はここでモデルをダウンロードする
        self.items[model] = sep
        return sep, True


def _free_gpu() -> None:
    try:
        import gc

        import torch

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _run_model(cache: ModelCache, model: str, src: Path, tmp: Path, label: str) -> tuple[Path, Path]:
    t0 = time.perf_counter()
    sep, loaded = cache.get(model)
    t1 = time.perf_counter()
    tmp.mkdir(parents=True, exist_ok=True)
    sep.output_dir = str(tmp)
    if getattr(sep, "model_instance", None) is not None:
        sep.model_instance.output_dir = str(tmp)
    files = sep.separate(str(src))
    t2 = time.perf_counter()
    TIMINGS[f"{label}_load"] = round(t1 - t0, 1)
    TIMINGS[f"{label}_separate"] = round(t2 - t1, 1)
    logging.info("%s: model=%s %s=%.1fs separate=%.1fs", label, model, "load" if loaded else "reuse", t1 - t0, t2 - t1)
    return _classify(files, tmp)


def _setup_logging() -> Path:
    """分離の詳細ログをファイルに残す（どの装置で計算したかを後から確認できるように。DEVLOG #13）。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / "separation.log"
    logging.basicConfig(
        filename=path, level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    return path


def _detect_engine(sep) -> dict:
    """実際に使われる計算装置を調べる。"""
    torch_device = str(getattr(sep, "torch_device", "cpu"))
    gpu_name = None
    if torch_device.startswith("cuda"):
        try:
            import torch

            gpu_name = torch.cuda.get_device_name(0)
        except Exception:
            gpu_name = "NVIDIA GPU"
    return {
        "torch_device": torch_device,
        "onnx_providers": list(getattr(sep, "onnx_execution_provider", None) or []),
        "gpu": gpu_name,
        "label": f"GPU（{gpu_name}）" if gpu_name else "CPU",
    }


def _subtract(a: Path, b: Path, dest: Path) -> None:
    """a - b を dest に書き出す（ハモリ = 伴奏+ハモリ − 伴奏）。"""
    import soundfile as sf

    x, sr = sf.read(str(a), always_2d=True)
    y, sr2 = sf.read(str(b), always_2d=True)
    if sr != sr2:
        raise RuntimeError("サンプリングレートが一致しません")
    n = min(len(x), len(y))
    diff = x[:n] - y[:n]
    peak = float(np.abs(diff).max()) or 1.0
    if peak > 1.0:
        diff = diff / peak
    sf.write(str(dest), diff, sr, subtype="PCM_16")


def _use_dml() -> bool:
    """モデルを DirectML で開くようにする。CPU の設定のまま Separator を使い、モデルを開くところだけを差しかえる。"""
    import onnxruntime as ort

    if "DmlExecutionProvider" not in ort.get_available_providers():
        logging.error("DirectML が使えないため、CPU で分離します")
        return False
    base = getattr(ort.InferenceSession, "base", ort.InferenceSession)

    def session(path, sess_options=None, providers=None, **kw):
        o = sess_options or ort.SessionOptions()
        o.enable_mem_pattern = False  # DirectML ではこの 2 つが必要
        o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        s = base(path, sess_options=o, providers=[("DmlExecutionProvider", {"device_id": int(os.environ.get("HAMORU_DML_ID", 0))})], **kw)
        if "DmlExecutionProvider" not in s.get_providers():
            raise RuntimeError("DirectML でモデルを開けませんでした")
        return s

    session.base = base
    ort.InferenceSession = session
    return True


def _no_dml() -> None:
    import onnxruntime as ort

    ort.InferenceSession = getattr(ort.InferenceSession, "base", ort.InferenceSession)


class Engine:
    """計算装置とモデルを1度だけ準備し、複数の曲で使い回す。"""

    def __init__(self, models_dir: str, dml: bool = False):
        from audio_separator.separator import Separator

        if dml:
            # NVIDIA もある PC で RoFormer に回らないように。環境変数で隠すと、NVIDIA の DirectML 自体が落ちる
            import torch

            torch.cuda.is_available = lambda: False
        Path(models_dir).mkdir(parents=True, exist_ok=True)
        self.models_dir = models_dir
        probe = Separator(log_level=logging.INFO, model_file_dir=models_dir, output_format="WAV")
        self.info = _detect_engine(probe)
        self.gpu = bool(self.info["gpu"])
        self.caches: dict[str, ModelCache] = {}
        self.dml = dml and not self.gpu and _use_dml()
        if self.gpu:
            self.info["models"] = "RoFormer（PyTorch・半精度）"
        elif self.dml:
            self.info.update(models="MDX-Net（ONNX）", label="GPU（DirectML）", onnx_providers=["DmlExecutionProvider"])
        else:
            self.info["models"] = "MDX-Net（ONNX）"
        logging.info("engine=%s", self.info)

    def preset(self, quality: str) -> dict:
        table = GPU_MODEL_PRESETS if self.gpu else DML_MODEL_PRESETS if self.dml else MODEL_PRESETS
        return table.get(quality, table["medium"])

    def cache(self, quality: str) -> ModelCache:
        """品質ごとに overlap が違うので、Separator も品質ごとに分ける。"""
        if quality not in self.caches:
            from audio_separator.separator import Separator

            preset = self.preset(quality)
            if self.gpu:
                params = {"segment_size": 256, "override_model_segment_size": False, "batch_size": 1,
                          "overlap": preset["overlap"], "pitch_shift": 0}
                # use_autocast: RTX の Tensor コアで半精度計算する。音質への影響は聞き分けられない程度で、2倍近く速い
                factory = lambda: Separator(log_level=logging.INFO, model_file_dir=self.models_dir, output_format="WAV",
                                            use_autocast=True, mdxc_params=params)
            elif self.dml:
                params = {"hop_length": 1024, "segment_size": 256, "batch_size": 1, "overlap": preset["overlap"], "enable_denoise": preset["denoise"]}
                factory = lambda: Separator(log_level=logging.INFO, model_file_dir=self.models_dir, output_format="WAV", mdx_params=params)
            else:
                factory = lambda: Separator(log_level=logging.INFO, model_file_dir=self.models_dir, output_format="WAV")
            # 別の品質のモデルが GPU に残らないよう、ほかの品質のキャッシュは捨てる
            self.caches.clear()
            _free_gpu()
            self.caches[quality] = ModelCache(factory)
        return self.caches[quality]

    def run(self, payload: dict) -> dict:
        TIMINGS.clear()
        src = Path(payload["source"])
        out = Path(payload["out_dir"])
        mode = payload["mode"]
        quality = payload["quality"]
        preset = self.preset(quality)
        cache = self.cache(quality)
        logging.info("job mode=%s quality=%s preset=%s src=%s", mode, quality, preset, src.name)
        emit(type="engine", engine=self.info)
        on = self.info["label"]
        t_start = time.perf_counter()
        with tempfile.TemporaryDirectory(dir=out) as t:
            tmp = Path(t)
            if mode == "inst":
                emit(type="progress", progress=10, step=f"ボーカルを分離中 ・ {on}")
                v, o = _run_model(cache, preset["vocals"], src, tmp / "a", "vocals")
                shutil.move(v, out / "lead.wav")
                shutil.move(o, out / "inst.wav")
                stems = ["lead", "inst"]
            elif mode == "harmony":
                emit(type="progress", progress=10, step=f"メインボーカルを分離中（ハモリは伴奏に残します） ・ {on}")
                v, o = _run_model(cache, preset["karaoke"], src, tmp / "a", "karaoke")
                shutil.move(v, out / "lead.wav")
                shutil.move(o, out / "inst.wav")
                stems = ["lead", "inst"]
            elif mode == "three":
                emit(type="progress", progress=8, step=f"メインボーカルを分離中（1/2） ・ {on}")
                lead, inst_with_backing = _run_model(cache, preset["karaoke"], src, tmp / "a", "karaoke")
                emit(type="progress", progress=50, step=f"伴奏とハモリを切り分け中（2/2） ・ {on}")
                _, inst = _run_model(cache, preset["vocals"], src, tmp / "b", "vocals")
                emit(type="progress", progress=88, step="ハモリトラックを書き出し中")
                _subtract(inst_with_backing, inst, out / "backing.wav")
                shutil.move(lead, out / "lead.wav")
                shutil.move(inst, out / "inst.wav")
                stems = ["lead", "backing", "inst"]
            else:
                raise ValueError(f"unknown mode: {mode}")
        TIMINGS["separation_total"] = round(time.perf_counter() - t_start, 1)
        logging.info("timings=%s", TIMINGS)
        return {"stems": stems, "timings": dict(TIMINGS)}


def main(payload: dict) -> None:
    """1曲だけ処理して終わる（v1.0 と同じ呼び出し方。テストや手動実行用）。"""
    log_path = _setup_logging()
    result = Engine(payload["models_dir"]).run(payload)
    emit(type="done", log=str(log_path), **result)


def serve(models_dir: str) -> None:
    """常駐モード（v1.1）。標準入力から1行1曲の JSON を受け取り、モデルを使い回して処理し続ける。

    標準入力が閉じられたら終了する（サーバー側がしばらく使われないと閉じて GPU メモリを返す）。
    """
    log_path = _setup_logging()
    engine = None
    emit(type="ready", pid=os.getpid())
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        job = None
        try:
            job = json.loads(line)
            if engine is None:
                engine = Engine(models_dir, bool(DML))
            try:
                result = engine.run(job)
            except Exception:
                if not engine.dml:
                    raise
                # AMD の GPU で失敗したら（メモリ不足・ドライバーの再起動など）、同じ曲を CPU でやり直す
                logging.exception("DirectML で失敗したため、CPU でやり直します")
                _no_dml()
                engine = Engine(models_dir)
                result = engine.run(job)
            emit(type="done", job=job.get("job"), log=str(log_path), **result)
        except Exception as e:
            logging.exception("job failed")
            emit(type="error", job=(job or {}).get("job"), message=f"{type(e).__name__}: {e}")
            _free_gpu()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--download":  # モデルだけ先に落とす（v2.0）。進み具合は tqdm の表示を親が読む
        from audio_separator.separator import Separator

        Separator(log_level=logging.WARNING, model_file_dir=sys.argv[2]).download_model_files(sys.argv[3])
        print("@@done", flush=True)
    elif len(sys.argv) >= 2 and sys.argv[1] == "--serve":
        serve(sys.argv[2])
    else:
        try:
            main(json.loads(sys.argv[1]))
        except Exception as e:
            emit(type="error", message=f"{type(e).__name__}: {e}")
            sys.exit(1)
