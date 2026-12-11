"""ローカル曲ライブラリ。

1曲 = data/library/<track_id>/ フォルダ:
  meta.json        曲名・アーティスト・キー・BPM・分離モード など
  source.<ext>     元の音源
  lead.wav         メインボーカル
  backing.wav      ハモリ（3トラックモードのみ）
  inst.wav         伴奏（ハモリ残しモードではハモリを含む）
  lyrics.lrc       歌詞（任意）
  translation.json 訳詞キャッシュ {"ja": [...], "zh": [...]}
"""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from .config import LIBRARY_DIR, ensure_dirs

STEM_NAMES = ("lead", "backing", "inst")


def _safe_id(track_id: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{12}", track_id):
        raise ValueError("invalid track id")
    return track_id


def track_dir(track_id: str) -> Path:
    return LIBRARY_DIR / _safe_id(track_id)


def new_track(source: Path, title: str, artist: str = "") -> dict[str, Any]:
    ensure_dirs()
    track_id = uuid.uuid4().hex[:12]
    d = LIBRARY_DIR / track_id
    d.mkdir(parents=True)
    shutil.copy2(source, d / f"source{source.suffix.lower()}")
    # v1.2：埋め込みのジャケットと、ファイル名からは分からないアーティスト名を読む
    from .cover import read_tags

    tags = read_tags(source)
    if tags["cover"]:
        (d / f"cover{tags['cover_ext']}").write_bytes(tags["cover"])
    meta = {
        "id": track_id,
        "title": title,
        "artist": artist or tags["artist"] or "",
        "has_cover": bool(tags["cover"]),
        "created_at": time.time(),
        "status": "queued",
        "stems": [],
    }
    write_meta(track_id, meta)
    return meta


def read_meta(track_id: str) -> dict[str, Any]:
    p = track_dir(track_id) / "meta.json"
    return json.loads(p.read_text(encoding="utf-8"))


def write_meta(track_id: str, meta: dict[str, Any]) -> None:
    p = track_dir(track_id) / "meta.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def update_meta(track_id: str, **patch: Any) -> dict[str, Any]:
    meta = read_meta(track_id)
    meta.update(patch)
    write_meta(track_id, meta)
    return meta


def list_tracks() -> list[dict[str, Any]]:
    ensure_dirs()
    out = []
    for d in LIBRARY_DIR.iterdir():
        if (d / "meta.json").exists():
            try:
                out.append(json.loads((d / "meta.json").read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                continue
    out.sort(key=lambda m: m.get("created_at", 0), reverse=True)
    return out


def delete_track(track_id: str) -> None:
    shutil.rmtree(track_dir(track_id), ignore_errors=True)


def source_path(track_id: str) -> Path | None:
    for p in track_dir(track_id).glob("source.*"):
        return p
    return None


def cover_path(track_id: str) -> Path | None:
    for p in track_dir(track_id).glob("cover.*"):
        return p
    return None


def stem_path(track_id: str, stem: str) -> Path:
    if stem not in STEM_NAMES:
        raise ValueError("invalid stem")
    return track_dir(track_id) / f"{stem}.wav"


def lyrics_path(track_id: str) -> Path:
    return track_dir(track_id) / "lyrics.lrc"


def translation_cache(track_id: str) -> dict[str, list[str]]:
    p = track_dir(track_id) / "translation.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def save_translation(track_id: str, lang: str, lines: list[str]) -> None:
    cache = translation_cache(track_id)
    cache[lang] = lines
    (track_dir(track_id) / "translation.json").write_text(
        json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
    )
