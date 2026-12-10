"""LRC 形式の歌詞を扱う。

対応形式:
  [mm:ss.xx]歌詞
  [mm:ss.xx][mm:ss.xx]同じ歌詞が複数回
  [offset:+500]   全体のずれ（ミリ秒）
同じタイムスタンプの行が2つ続く場合は「原文 + 訳」とみなす（多くの配信サービスの二言語 LRC 形式）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

TIME_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
OFFSET_RE = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
META_RE = re.compile(r"^\[(ti|ar|al|by|re|ve|length):(.*)\]$", re.IGNORECASE)


@dataclass
class LyricLine:
    time: float  # 秒
    text: str
    translation: str = ""


@dataclass
class Lyrics:
    lines: list[LyricLine] = field(default_factory=list)
    meta: dict[str, str] = field(default_factory=dict)
    offset: float = 0.0  # 秒（LRC の [offset] タグ由来）

    def to_dict(self) -> dict:
        return {"lines": [asdict(l) for l in self.lines], "meta": self.meta, "offset": self.offset}


def _to_seconds(m: str, s: str, frac: str | None) -> float:
    sec = int(m) * 60 + int(s)
    if frac:
        sec += int(frac) / (10 ** len(frac))
    return round(sec, 3)


def parse_lrc(text: str) -> Lyrics:
    lyrics = Lyrics()
    raw: list[tuple[float, str]] = []
    for line in text.replace("﻿", "").splitlines():
        line = line.strip()
        if not line:
            continue
        if m := OFFSET_RE.match(line):
            lyrics.offset = int(m.group(1)) / 1000.0
            continue
        if m := META_RE.match(line):
            lyrics.meta[m.group(1).lower()] = m.group(2).strip()
            continue
        times = list(TIME_RE.finditer(line))
        if not times:
            continue
        content = TIME_RE.sub("", line).strip()
        for t in times:
            raw.append((_to_seconds(t.group(1), t.group(2), t.group(3)), content))

    raw.sort(key=lambda x: x[0])
    for t, content in raw:
        prev = lyrics.lines[-1] if lyrics.lines else None
        if prev and abs(prev.time - t) < 1e-3 and not prev.translation and content:
            prev.translation = content  # 同時刻の2行目は訳とみなす
        else:
            lyrics.lines.append(LyricLine(time=t, text=content))
    return lyrics


def plain_to_lines(text: str) -> list[str]:
    """タイムスタンプなしの訳文（1行ずつ）を配列にする。"""
    return [l.strip() for l in text.replace("﻿", "").splitlines() if l.strip()]


def attach_translation(lyrics: Lyrics, translations: list[str]) -> Lyrics:
    """歌詞のある行（空行以外）に順番に訳を割り当てる。"""
    it = iter(translations)
    for line in lyrics.lines:
        if not line.text:
            continue
        try:
            line.translation = next(it)
        except StopIteration:
            break
    return lyrics


def line_index_at(lyrics: Lyrics, t: float, user_offset: float = 0.0) -> int:
    """再生位置 t（秒）で表示すべき行の index。歌詞前は -1。"""
    t = t + lyrics.offset + user_offset
    idx = -1
    for i, line in enumerate(lyrics.lines):
        if line.time <= t:
            idx = i
        else:
            break
    return idx
