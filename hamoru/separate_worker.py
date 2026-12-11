"""分離ワーカー（別プロセスで実行）。

使い方（サーバーから自動で呼ばれる）:
    python -m hamoru.separate_worker '<json>'

標準出力に "@@{json}" 形式で進捗を書き出し、親プロセスが読み取る。
"""

from __future__ import annotations

import json
import logging
import shutil
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from .config import GPU_MODEL_PRESETS, LOG_DIR, MODEL_PRESETS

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


def _run_model(sep, model: str, src: Path, tmp: Path, label: str) -> tuple[Path, Path]:
    sep.output_dir = str(tmp)
    t0 = time.perf_counter()
    sep.load_model(model_filename=model)  # 初回はここでモデルをダウンロードする
    t1 = time.perf_counter()
    files = sep.separate(str(src))
    t2 = time.perf_counter()
    TIMINGS[f"{label}_load"] = round(t1 - t0, 1)
    TIMINGS[f"{label}_separate"] = round(t2 - t1, 1)
    logging.info("%s: model=%s load=%.1fs separate=%.1fs", label, model, t1 - t0, t2 - t1)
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


def main(payload: dict) -> None:
    log_path = _setup_logging()
    from audio_separator.separator import Separator

    src = Path(payload["source"])
    out = Path(payload["out_dir"])
    mode = payload["mode"]
    quality = payload["quality"]
    Path(payload["models_dir"]).mkdir(parents=True, exist_ok=True)

    t_start = time.perf_counter()
    # 1回目は装置を調べるだけ。GPU の有無で使うモデルとパラメータを決めてから作り直す
    probe = Separator(log_level=logging.INFO, model_file_dir=payload["models_dir"], output_format="WAV")
    engine = _detect_engine(probe)
    if engine["gpu"]:
        preset = GPU_MODEL_PRESETS.get(quality, GPU_MODEL_PRESETS["medium"])
        sep = Separator(
            log_level=logging.INFO, model_file_dir=payload["models_dir"], output_format="WAV",
            mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1, "overlap": preset["overlap"], "pitch_shift": 0},
        )
        engine["models"] = "RoFormer（PyTorch）"
    else:
        preset = MODEL_PRESETS.get(quality, MODEL_PRESETS["medium"])
        sep = probe
        engine["models"] = "MDX-Net（ONNX）"
    logging.info("engine=%s preset=%s mode=%s", engine, preset, mode)
    emit(type="engine", engine=engine)
    on = engine["label"]

    with tempfile.TemporaryDirectory(dir=out) as t:
        tmp = Path(t)
        if mode == "inst":
            emit(type="progress", progress=10, step=f"ボーカルを分離中 ・ {on}")
            v, o = _run_model(sep, preset["vocals"], src, tmp / "a", "vocals")
            shutil.move(v, out / "lead.wav")
            shutil.move(o, out / "inst.wav")
            stems = ["lead", "inst"]
        elif mode == "harmony":
            emit(type="progress", progress=10, step=f"メインボーカルを分離中（ハモリは伴奏に残します） ・ {on}")
            v, o = _run_model(sep, preset["karaoke"], src, tmp / "a", "karaoke")
            shutil.move(v, out / "lead.wav")
            shutil.move(o, out / "inst.wav")
            stems = ["lead", "inst"]
        elif mode == "three":
            emit(type="progress", progress=8, step=f"メインボーカルを分離中（1/2） ・ {on}")
            lead, inst_with_backing = _run_model(sep, preset["karaoke"], src, tmp / "a", "karaoke")
            emit(type="progress", progress=50, step=f"伴奏とハモリを切り分け中（2/2） ・ {on}")
            _, inst = _run_model(sep, preset["vocals"], src, tmp / "b", "vocals")
            emit(type="progress", progress=88, step="ハモリトラックを書き出し中")
            _subtract(inst_with_backing, inst, out / "backing.wav")
            shutil.move(lead, out / "lead.wav")
            shutil.move(inst, out / "inst.wav")
            stems = ["lead", "backing", "inst"]
        else:
            raise ValueError(f"unknown mode: {mode}")
    TIMINGS["separation_total"] = round(time.perf_counter() - t_start, 1)
    logging.info("timings=%s", TIMINGS)
    emit(type="done", stems=stems, timings=TIMINGS, log=str(log_path))


if __name__ == "__main__":
    try:
        main(json.loads(sys.argv[1]))
    except Exception as e:
        emit(type="error", message=f"{type(e).__name__}: {e}")
        sys.exit(1)
