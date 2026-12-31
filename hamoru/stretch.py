"""再生の速さとキーを変える（v2.1・DEVLOG #114・#120）。速さは、高さはそのままで長さだけを変える（WSOLA）。
キーは、先に長さを変えてから読む速さで元の長さに戻す（高さだけが変わる）。

全部のトラックを同じ切り方でつなぐので、声と伴奏の位相がずれない。切る位置は、混ぜた音で 1 回だけ決める。
"""

from __future__ import annotations

import numpy as np

WIN_SEC, SEEK_SEC, DOWN = 0.08, 0.012, 4


def _cuts(mono: np.ndarray, rate: float, n: int, tol: int) -> list[int]:
    """窓ごとに、元の音のどこから取るか。直前の続きといちばん似ている所を、狙いの位置の近くから選ぶ。"""
    hop, total = n // 2, len(mono)
    count = max(1, int(np.ceil(total / rate / hop)))
    x = np.pad(mono, (0, n * 2 + tol * 2))
    d = len(x) // DOWN
    low = x[: d * DOWN].reshape(-1, DOWN).mean(axis=1)
    ln, lt, lh = n // DOWN, tol // DOWN, hop // DOWN
    out, prev = [0], 0
    for k in range(1, count):
        want = min(int(k * hop * rate) // DOWN, d - ln - lt - 1)
        lo = max(0, want - lt)
        area = low[lo: want + lt + ln]
        ref = low[prev + lh: prev + lh + ln]
        if len(ref) < ln or len(area) <= ln:
            best = max(0, want)
        else:
            c = np.correlate(area, ref, "valid")
            e = np.cumsum(np.concatenate([[0.0], area.astype("float64") ** 2]))
            best = lo + int(np.argmax(c / np.sqrt(np.maximum(e[ln:] - e[:-ln], 1e-9))))
        out.append(best * DOWN)
        prev = best
    return out


def stretch(stems: dict[str, np.ndarray], rate: float, sr: int, key: int = 0) -> dict[str, np.ndarray]:
    """rate 倍の速さ、key 半音（-12〜12）。"""
    if not stems or not key:
        return _wsola(stems, rate, sr)
    import soxr

    up = 2 ** (key / 12)
    out = {}
    for s, a in _wsola(stems, rate / up, sr).items():
        n = int(round(len(stems[s]) / rate))
        y = soxr.resample(a, sr * up, sr).astype("float32", copy=False)[:n]
        out[s] = np.ascontiguousarray(np.pad(y, ((0, n - len(y)), (0, 0))))
    return out


def _wsola(stems: dict[str, np.ndarray], rate: float, sr: int) -> dict[str, np.ndarray]:
    if not stems or abs(rate - 1.0) < 1e-3:
        return dict(stems)
    n = int(WIN_SEC * sr) // (2 * DOWN) * (2 * DOWN)
    hop, tol = n // 2, int(SEEK_SEC * sr) // DOWN * DOWN
    total = max(len(a) for a in stems.values())
    mix = np.zeros(total, dtype="float32")
    for a in stems.values():
        mix[: len(a)] += a.mean(axis=1)
    cuts = _cuts(mix, rate, n, tol)
    win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / n)).astype("float32")[:, None]
    size = int(round(total / rate))
    out = {}
    for s, a in stems.items():
        y = np.zeros((hop * (len(cuts) + 1), 2), dtype="float32")
        for k, c in enumerate(cuts):
            seg = a[c: c + n]
            if len(seg):
                y[k * hop: k * hop + len(seg)] += seg * win[: len(seg)]
        y[:hop] += a[:hop] * (1 - win[:hop])[: len(a[:hop])] if len(a) >= hop else 0  # 頭は半分の窓しかかからない
        out[s] = np.ascontiguousarray(y[:size])
    return out
