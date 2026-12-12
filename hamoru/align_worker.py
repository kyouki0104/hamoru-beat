"""時間のない歌詞を、分離したボーカルに合わせて LRC にする（v1.3・DEVLOG #57）。

別プロセスで動かす（分離と同じ理由：GPU メモリを確実に返すため）。
  python -m hamoru.align_worker <request.json>
進み具合は標準出力に「@@{json}」の行で知らせる。

使うもの：stable-ts（MIT）の align。Whisper（MIT）の音声認識モデルで、与えた歌詞の
各行が「いつ歌われているか」を探す（文字起こしではなく、答えの歌詞に時間を当てはめる＝強制アラインメント）。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path


def say(**msg) -> None:
    print("@@" + json.dumps(msg, ensure_ascii=False), flush=True)


def load_audio_16k(path: str):
    """ffmpeg に頼らず、soundfile で読み 16kHz モノラルにする（Windows で ffmpeg がなくても動くように）。"""
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = data.mean(axis=1)
    if sr != 16000:
        try:
            import soxr

            mono = soxr.resample(mono, sr, 16000)
        except ImportError:
            import librosa

            mono = librosa.resample(mono, orig_sr=sr, target_sr=16000)
    return np.ascontiguousarray(mono, dtype=np.float32)


def main(req_path: str) -> int:
    req = json.loads(Path(req_path).read_text(encoding="utf-8"))
    lines: list[str] = req["lines"]
    t0 = time.perf_counter()
    say(progress=5, step="音声認識モデルを準備中")
    try:
        import torch

        from hamoru._torchaudio_shim import install as _shim

        _shim()  # torchaudio が配布されていない PyTorch でも stable-ts を動かす
        import stable_whisper
    except Exception as e:
        from hamoru.config import AI_PARTS_HINT
        say(error=f"AI の部品が入っていません（{AI_PARTS_HINT}）：{e}")
        return 2
    device = req.get("device") or ("cuda" if torch.cuda.is_available() else "cpu")
    model_name = req.get("model") or ("small" if device == "cuda" else "base")
    try:
        model = stable_whisper.load_model(model_name, device=device, download_root=req.get("cache_dir") or None)
    except Exception as e:
        say(error=f"音声認識モデルを読み込めませんでした：{e}")
        return 3
    say(progress=30, step="ボーカルを読み込み中", model=model_name, device=device)
    audio = load_audio_16k(req["audio"])
    say(progress=40, step="歌詞の時間を合わせています")
    text = "\n".join(lines)
    try:
        result = model.align(audio, text, language=req.get("language") or None, original_split=True,
                             fast_mode=False, verbose=None)
    except Exception as e:
        say(error=f"時間を合わせられませんでした：{e}")
        return 4
    segs = [{"start": float(s.start), "end": float(s.end), "text": s.text.strip()} for s in result.segments]
    say(progress=95, step="LRC にまとめています")
    say(done=True, segments=segs, seconds=round(time.perf_counter() - t0, 1), model=model_name, device=device)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
