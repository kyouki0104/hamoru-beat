"""分離ワーカー（別プロセスで実行）。

使い方（サーバーから自動で呼ばれる）:
    python -m hamoru.separate_worker '<json>'

標準出力に "@@{json}" 形式で進捗を書き出し、親プロセスが読み取る。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

from .config import MODEL_PRESETS

VOCAL_WORDS = ("vocals", "karaoke", "lead")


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


def _run_model(sep, model: str, src: Path, tmp: Path) -> tuple[Path, Path]:
    sep.output_dir = str(tmp)
    sep.load_model(model_filename=model)
    files = sep.separate(str(src))
    return _classify(files, tmp)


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
    from audio_separator.separator import Separator

    src = Path(payload["source"])
    out = Path(payload["out_dir"])
    mode = payload["mode"]
    models = MODEL_PRESETS.get(payload["quality"], MODEL_PRESETS["medium"])
    Path(payload["models_dir"]).mkdir(parents=True, exist_ok=True)

    sep = Separator(log_level=30, model_file_dir=payload["models_dir"], output_format="WAV")
    with tempfile.TemporaryDirectory(dir=out) as t:
        tmp = Path(t)
        if mode == "inst":
            emit(type="progress", progress=10, step="ボーカルを分離中")
            v, o = _run_model(sep, models["vocals"], src, tmp / "a")
            shutil.move(v, out / "lead.wav")
            shutil.move(o, out / "inst.wav")
            stems = ["lead", "inst"]
        elif mode == "harmony":
            emit(type="progress", progress=10, step="メインボーカルを分離中（ハモリは伴奏に残します）")
            v, o = _run_model(sep, models["karaoke"], src, tmp / "a")
            shutil.move(v, out / "lead.wav")
            shutil.move(o, out / "inst.wav")
            stems = ["lead", "inst"]
        elif mode == "three":
            emit(type="progress", progress=8, step="メインボーカルを分離中（1/2）")
            lead, inst_with_backing = _run_model(sep, models["karaoke"], src, tmp / "a")
            emit(type="progress", progress=50, step="伴奏とハモリを切り分け中（2/2）")
            _, inst = _run_model(sep, models["vocals"], src, tmp / "b")
            emit(type="progress", progress=88, step="ハモリトラックを書き出し中")
            _subtract(inst_with_backing, inst, out / "backing.wav")
            shutil.move(lead, out / "lead.wav")
            shutil.move(inst, out / "inst.wav")
            stems = ["lead", "backing", "inst"]
        else:
            raise ValueError(f"unknown mode: {mode}")
    emit(type="done", stems=stems)


if __name__ == "__main__":
    try:
        main(json.loads(sys.argv[1]))
    except Exception as e:
        emit(type="error", message=f"{type(e).__name__}: {e}")
        sys.exit(1)
