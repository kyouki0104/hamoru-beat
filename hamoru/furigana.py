"""日本語の歌詞にふりがなを付ける（v1.4・DEVLOG #68）。

fugashi（MeCab）＋ unidic-lite で単語に分け、漢字を含む単語にだけ読みを付ける。
送りがなは読みから外す（例：歌う → 歌[うた]う）。
歌詞では「運命」を「さだめ」と読ませるような特別な読みがあるので、曲ごとに読みを直せる（furigana.json）。
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from . import library

_KANJI = re.compile(r"[㐀-鿿豈-﫿々〆ヵヶ]")
_tagger = None
_lock = threading.Lock()


def available() -> bool:
    try:
        import fugashi  # noqa: F401
        import unidic_lite  # noqa: F401
        return True
    except ImportError:
        return False


def _get_tagger():
    global _tagger
    with _lock:
        if _tagger is None:
            import fugashi
            _tagger = fugashi.Tagger()
        return _tagger


def to_hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def has_kanji(s: str) -> bool:
    return bool(_KANJI.search(s))


def split_okurigana(surface: str, reading: str) -> list[list]:
    """「歌う」「うたう」→ [["歌","うた"],["う",None]]。合わないときは単語全体に読みを付ける。"""
    reading = to_hira(reading)
    parts = re.findall(r"[㐀-鿿豈-﫿々〆ヵヶ]+|[^㐀-鿿豈-﫿々〆ヵヶ]+", surface)
    pattern = "".join("(.+?)" if has_kanji(p) else "(" + re.escape(to_hira(p)) + ")" for p in parts)
    m = re.fullmatch(pattern, reading)
    if not m:
        return [[surface, reading]]
    return [[p, g] if has_kanji(p) else [p, None] for p, g in zip(parts, m.groups())]


def _tag(text: str) -> list[list]:
    out: list[list] = []
    for w in _get_tagger()(text):
        s = w.surface
        kana = getattr(w.feature, "kana", None)
        # 単語の前の空白（MeCab は消す）を戻す
        if w.white_space:
            out.append([w.white_space, None])
        if has_kanji(s) and kana and kana != "*":
            out.extend(split_okurigana(s, kana))
        else:
            out.append([s, None])
    return out


def ruby(text: str, overrides: dict[str, str] | None = None) -> list[list]:
    """1 行を [文字, 読み or None] の並びにする。overrides の単語は指定の読みを優先する。"""
    if not text or not has_kanji(text):
        return [[text, None]] if text else []
    ov = {k: v for k, v in (overrides or {}).items() if k and v}
    if not ov:
        return _merge(_tag(text))
    pat = re.compile("|".join(re.escape(k) for k in sorted(ov, key=len, reverse=True)))
    out: list[list] = []
    pos = 0
    for m in pat.finditer(text):
        if m.start() > pos:
            out.extend(_tag(text[pos:m.start()]))
        out.append([m.group(0), ov[m.group(0)]])
        pos = m.end()
    if pos < len(text):
        out.extend(_tag(text[pos:]))
    return _merge(out)


def _merge(segs: list[list]) -> list[list]:
    """読みのない部分が続くときはひとつにまとめる（表示を軽くする）。"""
    out: list[list] = []
    for s, r in segs:
        if r is None and out and out[-1][1] is None:
            out[-1][0] += s
        else:
            out.append([s, r])
    return out


def words(lines: list[str], overrides: dict[str, str] | None = None) -> list[dict]:
    """歌詞の中の読みが付く単語の一覧（読みを直す画面用）。"""
    seen: dict[str, dict] = {}
    ov = overrides or {}
    for line in lines:
        if not has_kanji(line):
            continue
        for w in _get_tagger()(line):
            s = w.surface
            if not has_kanji(s) or s in seen:
                continue
            kana = getattr(w.feature, "kana", None)
            seen[s] = {"word": s, "auto": to_hira(kana) if kana and kana != "*" else "", "reading": ov.get(s, "")}
    for k, v in ov.items():  # 自分で足した単語（複数の語をまたぐもの）
        if k not in seen:
            seen[k] = {"word": k, "auto": "", "reading": v}
    return list(seen.values())


# ---------- 曲ごとの読みの直し ----------
def _path(track_id: str) -> Path:
    return library.track_dir(track_id) / "furigana.json"


def load_overrides(track_id: str) -> dict[str, str]:
    p = _path(track_id)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items() if k and v}
    except (OSError, ValueError):
        return {}


def save_overrides(track_id: str, data: dict[str, str]) -> dict[str, str]:
    clean = {}
    for k, v in data.items():
        k, v = str(k).strip()[:40], to_hira(str(v).strip())[:60]
        if k and v and has_kanji(k):
            clean[k] = v
    _path(track_id).write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean
