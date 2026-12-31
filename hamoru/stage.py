"""配信の画面まわり（v2.3・DEVLOG #96）：/live の設定と背景画像、いま歌っている行の読み取り口、区間ごとのハモリ。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import library, match
from .config import DATA_DIR

STYLES = ("neon", "glass", "outline", "flow", "scroll3", "type", "bar", "line", "single", "bilingual",
          # v2.0 の画面から
          "pop", "wave", "film", "stack", "scatter", "dyn", "album", "vinyl", "phrase", "glitch", "flip", "spot", "rainbow",
          "fire", "ice", "gold", "heart", "solid", "bubble", "punch", "ink", "pixel", "aurora")
FONTS = ("", "yahei", "simhei", "simsun", "kaiti", "dengxian", "fangsong", "jhenghei", "youyuan", "stzhongsong", "lisu", "stxingkai",
         "stxinwei", "fzshuti", "fzyaoti", "sthupo", "stcaiyun", "custom")
CHOICES = {"style": STYLES, "orientation": ("horizontal", "vertical"), "bg": ("none", "green", "dim", "image", "card", "cover", "flow", "stars", "blue"), "font": FONTS,
           "pos": ("", "top", "middle", "bottom"), "align": ("left", "center", "right")}
RANGES = {"font_size": (18, 200), "speed": (50, 200), "glow": (0, 100), "x": (-90, 90), "y": (-90, 90), "zoom": (0.4, 2.5)}


def check_live(patch: dict[str, Any]) -> dict[str, Any]:
    """知っている項目だけを通す（値が変なら断る）。"""
    out: dict[str, Any] = {}
    for k, v in patch.items():
        if k in CHOICES:
            if v not in CHOICES[k]:
                raise ValueError("配信用歌詞の設定が正しくありません")
            out[k] = v
        elif k in RANGES:
            lo, hi = RANGES[k]
            n = float(v)
            if n != n:
                raise ValueError("配信用歌詞の設定が正しくありません")
            n = max(lo, min(hi, n))
            out[k] = int(n) if n == int(n) else round(n, 3)
        elif k in ("primary", "accent"):
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)):
                raise ValueError("配信用歌詞の設定が正しくありません")
            out[k] = v
        elif k in ("show_translation", "show_title", "show_next"):
            out[k] = bool(v)
    return out


# ---------- 画像（背景・歌単のアイコン） ----------
def save_image(stem: str, data: bytes) -> Path:
    if len(data) > match.MAX_COVER_BYTES:
        raise ValueError("画像は 8 MB までです")
    ext = match.image_ext(data)
    if not ext:
        raise ValueError("JPG・PNG・WebP の画像を選んでください")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    drop_image(stem)
    p = DATA_DIR / f"{stem}{ext}"
    p.write_bytes(data)
    return p


def image(stem: str) -> Path | None:
    return next(iter(DATA_DIR.glob(f"{stem}.*")), None)


def drop_image(stem: str) -> None:
    for p in DATA_DIR.glob(f"{stem}.*"):
        p.unlink(missing_ok=True)


# ---------- いま歌っている行（VTuber のソフトなどが読む） ----------
def now(st: dict[str, Any], ly: dict[str, Any] | None) -> dict[str, Any]:
    if not ly:
        return {"playing": False, "title": "", "artist": "", "time": 0, "duration": 0, "line": -1, "text": "", "translation": "",
                "next": "", "progress": 0}
    lines, t = ly["lines"], st["time"] + ly["offset"] + ly["user_offset"]
    i = -1
    while i + 1 < len(lines) and lines[i + 1]["time"] <= t:
        i += 1
    cur = lines[i] if i >= 0 else None
    nxt = lines[i + 1] if i + 1 < len(lines) else None
    end = nxt["time"] if nxt else (cur["time"] + 5 if cur else 0)
    return {"playing": st["playing"], "title": ly["title"], "artist": ly["artist"], "time": round(st["time"], 2),
            "duration": round(st["duration"], 2), "line": i, "text": cur["text"] if cur else "",
            "translation": cur.get("translation", "") if cur else "", "next": nxt["text"] if nxt else "",
            "progress": round(max(0.0, min(1.0, (t - cur["time"]) / max(0.3, end - cur["time"]))), 3) if cur else 0}


# ---------- 区間ごとのハモリ ----------
def check_sections(items: list[dict[str, Any]], duration: float | None = None) -> list[dict[str, Any]]:
    """[{start, end, on}]。時間順に並べ、重なりは断る。"""
    out = []
    for s in items:
        a, b = float(s["start"]), float(s["end"])
        if not 0 <= a < b < 36000:
            raise ValueError("区間の時間が正しくありません")
        out.append({"start": round(a, 3), "end": round(min(b, duration) if duration else b, 3), "on": bool(s["on"])})
    out = sorted((s for s in out if s["start"] < s["end"]), key=lambda s: s["start"])
    if any(x["end"] > y["start"] + 1e-6 for x, y in zip(out, out[1:])):
        raise ValueError("区間が重なっています")
    if len(out) > 100:
        raise ValueError("区間は 100 個までです")
    return out


def suggest_sections(lines: list[dict[str, Any]], duration: float, gap: float = 6.0) -> list[dict[str, Any]]:
    """歌詞の空の行と長い間奏で区切る。最初は全部オン。"""
    groups: list[list[float]] = []
    prev = None
    for ln in lines:
        if not ln["text"].strip():
            prev = None
            continue
        if prev is None or ln["time"] - prev > gap:
            groups.append([])
        groups[-1].append(ln["time"])
        prev = ln["time"]
    starts = [g[0] for g in groups]
    return [{"start": round(a, 3), "end": round(b, 3), "on": True} for a, b in zip(starts, [*starts[1:], duration]) if b > a]


def sections_of(track_id: str) -> list[dict[str, Any]]:
    try:
        return library.read_meta(track_id).get("harmony_sections") or []
    except (OSError, ValueError):
        return []
