"""楽曲のキー（調）と BPM を推定する。

ボーカルを取り除いた伴奏から推定すると精度が上がるため、
分離後の伴奏トラックを入力に使う。

手法: クロマ特徴量（12音の強さ）を Krumhansl-Schmuckler のキープロファイル
24種（長調12 + 短調12）と相関比較し、最も相関の高いキーを選ぶ。
"""

from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np

NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
NOTE_NAMES_JA = ["ハ", "嬰ハ", "ニ", "変ホ", "ホ", "ヘ", "嬰ヘ", "ト", "変イ", "イ", "変ロ", "ロ"]

# Krumhansl & Kessler (1982) のキープロファイル
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


@dataclass
class KeyResult:
    tonic: str  # 例: "F"
    mode: str  # "major" / "minor"
    label: str  # 例: "F minor"
    label_ja: str  # 例: "ヘ短調"
    relative: str  # 平行調（ピッチ補正上は同じ音階）
    confidence: float  # 0〜1（1位と2位の相関差から算出）
    bpm: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def estimate_key_from_chroma(chroma_mean: np.ndarray) -> tuple[int, str, float, list[tuple[float, int, str]]]:
    """12次元のクロマ平均から (主音index, mode, 相関, 全候補) を返す。"""
    chroma_mean = np.asarray(chroma_mean, dtype=float)
    if chroma_mean.shape != (12,):
        raise ValueError("chroma_mean must have shape (12,)")
    scores: list[tuple[float, int, str]] = []
    for i in range(12):
        for mode, profile in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
            r = np.corrcoef(chroma_mean, np.roll(profile, i))[0, 1]
            scores.append((float(np.nan_to_num(r)), i, mode))
    scores.sort(reverse=True)
    best = scores[0]
    return best[1], best[2], best[0], scores


def _relative_of(tonic: int, mode: str) -> str:
    if mode == "major":
        return f"{NOTE_NAMES[(tonic + 9) % 12]} minor"
    return f"{NOTE_NAMES[(tonic + 3) % 12]} major"


def build_result(tonic: int, mode: str, scores: list[tuple[float, int, str]]) -> KeyResult:
    # 平行調（同じ音階）は 2位以下から除外して信頼度を計算する
    rel = _relative_of(tonic, mode)
    others = [s for s in scores[1:] if f"{NOTE_NAMES[s[1]]} {s[2]}" != rel]
    gap = scores[0][0] - (others[0][0] if others else 0.0)
    confidence = float(max(0.0, min(1.0, gap * 4)))
    ja_mode = "長調" if mode == "major" else "短調"
    return KeyResult(
        tonic=NOTE_NAMES[tonic],
        mode=mode,
        label=f"{NOTE_NAMES[tonic]} {mode}",
        label_ja=f"{NOTE_NAMES_JA[tonic]}{ja_mode}",
        relative=rel,
        confidence=round(confidence, 3),
    )


def analyze_file(path: str, max_seconds: float = 90.0) -> KeyResult:
    """音声ファイルからキーと BPM を推定する。"""
    import librosa  # 重いので遅延 import

    y, sr = librosa.load(path, sr=22050, mono=True, duration=max_seconds)
    if y.size == 0 or float(np.abs(y).max()) < 1e-4:
        raise ValueError("音声が無音か短すぎます")
    # 伴奏はすでにボーカルを除いてあるので、重い倍音分離（HPSS）は省く（DEVLOG #13）
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=2048)
    tonic, mode, _, scores = estimate_key_from_chroma(chroma.mean(axis=1))
    result = build_result(tonic, mode, scores)
    try:
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        result.bpm = round(float(np.atleast_1d(tempo)[0]), 1)
    except Exception:  # BPM は失敗してもキー結果は返す
        result.bpm = None
    return result
