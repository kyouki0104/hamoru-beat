"""音の高さ（v2.4・DEVLOG #97）：メインボーカルの旋律（お手本）と、マイクの声の高さ。採点はしない。

YIN（自己相関の一種）を numpy だけで計算する。旋律は 1 曲を数秒で調べ、曲のフォルダに pitch.json として残す。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from . import library

SR, WIN, HOP = 16000, 1024, 320  # 20 ms ごと
FMIN, FMAX = 70.0, 1050.0
QUIET, CLEAR = 0.008, 0.18
VERSION = 1


def yin(frames: np.ndarray, sr: int = SR) -> np.ndarray:
    """(枚数, 長さ) → MIDI 番号（小数）。声がないところは nan。長さは WIN + 最大の遅れ以上。"""
    lo, hi = int(sr / FMAX), int(sr / FMIN)
    n = frames.shape[1]
    w = n - hi
    x = frames - frames.mean(axis=1, keepdims=True)
    size = 1 << (n + w - 1).bit_length()
    f = np.fft.rfft(x, size)
    g = np.fft.rfft(x[:, :w][:, ::-1], size)
    corr = np.fft.irfft(f * g, size)[:, w - 1: w + hi]
    c = np.cumsum(np.pad(x.astype("float64") ** 2, ((0, 0), (1, 0))), axis=1)
    lag = np.arange(hi + 1)
    d = np.maximum(0.0, c[:, w: w + 1] + c[:, lag + w] - c[:, lag] - 2 * corr)
    cum = np.cumsum(d[:, 1:], axis=1)
    nd = np.ones_like(d)
    nd[:, 1:] = d[:, 1:] * lag[1:] / np.maximum(cum, 1e-12)
    out = np.full(len(x), np.nan)
    loud = np.sqrt((x ** 2).mean(axis=1)) > QUIET
    for i in np.flatnonzero(loud):
        r = nd[i]
        ok = np.flatnonzero(r[lo:hi] < CLEAR)
        if not len(ok):
            continue
        t = lo + ok[0]
        while t + 1 < hi and r[t + 1] < r[t]:
            t += 1
        a, b, e = r[t - 1], r[t], r[t + 1]
        den = a - 2 * b + e
        t = t + (0.5 * (a - e) / den if den > 1e-9 else 0.0)
        out[i] = 69 + 12 * math.log2(sr / t / 440)
    return out


def smooth(m: np.ndarray) -> np.ndarray:
    """1 音だけ飛んだところと、短すぎる切れ端を消す。"""
    out = m.copy()
    for i in range(len(m)):
        near = m[max(0, i - 2): i + 3]
        near = near[~np.isnan(near)]
        if np.isnan(m[i]) or len(near) < 3 or abs(np.median(near) - m[i]) > 2:
            out[i] = np.nan
    return out


def contour(audio: np.ndarray, sr: int) -> np.ndarray:
    x = audio.mean(axis=1) if audio.ndim == 2 else audio
    if sr != SR:
        import soxr

        x = soxr.resample(x, sr, SR)
    size = WIN + int(SR / FMIN)
    x = np.pad(x.astype("float32"), (size // 2, size))
    n = max(0, (len(x) - size) // HOP)
    parts = []
    for a in range(0, n, 2000):
        idx = np.arange(a, min(a + 2000, n))[:, None] * HOP + np.arange(size)
        parts.append(yin(x[idx]))
    return smooth(np.concatenate(parts)) if parts else np.zeros(0)


def pack(m: np.ndarray) -> list[float | None]:
    return [None if np.isnan(v) else round(float(v), 1) for v in m]


def _apart(lead: Path) -> np.ndarray | None:
    """別のプロセスで調べる。同じプロセスでやると、曲の頭の数秒で音を作る番が遅れて途切れる（DEVLOG #115）。"""
    import subprocess
    import sys
    import tempfile

    from .config import PROJECT_ROOT

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "m.npy"
        try:
            subprocess.run([sys.executable, "-m", "hamoru.pitch", str(lead), str(out)], cwd=str(PROJECT_ROOT),
                           creationflags=flags, timeout=180, capture_output=True, check=True)
            return np.load(out)
        except (OSError, subprocess.SubprocessError, ValueError):
            return None


def melody(track_id: str) -> dict[str, Any]:
    """曲のメインボーカルの旋律。{"hop": 秒, "midi": [...], "low": …, "high": …}"""
    import soundfile as sf

    lead: Path = library.stem_path(track_id, "lead")
    if not lead.exists():
        raise ValueError("この曲にはメインボーカルのトラックがありません")
    p = library.track_dir(track_id) / "pitch.json"
    stamp = [VERSION, lead.stat().st_mtime_ns, lead.stat().st_size]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("stamp") == stamp:
            return d
    except (OSError, ValueError):
        pass
    m = _apart(lead)
    if m is None:
        audio, sr = sf.read(str(lead), dtype="float32", always_2d=True)
        m = contour(audio, sr)
    good = m[~np.isnan(m)]
    d = {"stamp": stamp, "hop": HOP / SR, "midi": pack(m),
         "low": round(float(np.percentile(good, 2)), 1) if len(good) else None,
         "high": round(float(np.percentile(good, 98)), 1) if len(good) else None}
    p.write_text(json.dumps(d), encoding="utf-8")
    return d


def voiced(level: np.ndarray, hop: float) -> list[list[float]]:
    """声の大きさ（hop 秒ごと）→ 声が出ている区間。短い息継ぎはつなぎ、短すぎる音は捨てる。"""
    if not len(level):
        return []
    on = np.flatnonzero(level > max(0.004, float(np.percentile(level, 95)) * 0.12))
    out: list[list[float]] = []
    for i in on:
        a = float(i) * hop
        if out and a - out[-1][1] < 0.12:
            out[-1][1] = a + hop
        else:
            out.append([a, a + hop])
    return [[round(a, 2), round(b, 2)] for a, b in out if b - a >= 0.08]


def voice(track_id: str) -> list[list[float]]:
    """メインボーカルが実際に聞こえる区間（歌詞を声に合わせて 1 文字ずつ進めるのに使う・DEVLOG #115）。"""
    import soundfile as sf

    lead: Path = library.stem_path(track_id, "lead")
    if not lead.exists():
        return []
    p = library.track_dir(track_id) / "voice.json"
    stamp = [VERSION, lead.stat().st_mtime_ns, lead.stat().st_size]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("stamp") == stamp:
            return d["on"]
    except (OSError, ValueError, KeyError):
        pass
    with sf.SoundFile(str(lead)) as f:
        n = f.samplerate // 25  # 40 ms
        level = np.array([math.sqrt(float((b ** 2).mean())) for b in f.blocks(blocksize=n, dtype="float32", always_2d=True)])
        on = voiced(level, n / f.samplerate)
    p.write_text(json.dumps({"stamp": stamp, "on": on}), encoding="utf-8")
    return on


if __name__ == "__main__":  # python -m hamoru.pitch 声のファイル 出力.npy
    import sys

    import soundfile

    _x, _sr = soundfile.read(sys.argv[1], dtype="float32", always_2d=True)
    np.save(sys.argv[2], contour(_x, _sr))
