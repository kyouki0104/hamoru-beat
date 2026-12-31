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
        "cover_source": "embedded" if tags["cover"] else None,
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


def key_of(track_id: str) -> int:
    """曲ごとに決めたキー（半音・#120）。"""
    try:
        return max(-12, min(12, int(read_meta(track_id).get("key_shift") or 0)))
    except (OSError, ValueError, TypeError):
        return 0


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
    # 先に meta.json を消す。使用中のファイルが残っても、一覧には出ないように
    try:
        (track_dir(track_id) / "meta.json").unlink(missing_ok=True)
    except OSError:
        pass
    shutil.rmtree(track_dir(track_id), ignore_errors=True)


def source_path(track_id: str) -> Path | None:
    for p in track_dir(track_id).glob("source.*"):
        return p
    return None


def cover_path(track_id: str) -> Path | None:
    for p in track_dir(track_id).glob("cover.*"):
        return p
    return None


def set_cover(track_id: str, data: bytes, ext: str, source: str, store_url: str = "") -> dict[str, Any]:
    """ジャケットを差し替える（v1.3）。曲に埋め込まれていた元の画像は「元に戻す」用に残す。"""
    d = track_dir(track_id)
    meta = read_meta(track_id)
    cur = cover_path(track_id)
    if cur and meta.get("cover_source", "embedded") == "embedded" and not list(d.glob("orig_cover.*")):
        cur.replace(d / f"orig_cover{cur.suffix}")
    for p in d.glob("cover.*"):
        p.unlink(missing_ok=True)
    (d / f"cover{ext}").write_bytes(data)
    # iTunes のジャケットは、その曲のストアのページも覚えておき、ジャケットの近くに出す（Apple の決まり・DEVLOG #62）
    return update_meta(track_id, has_cover=True, cover_source=source, cover_store_url=store_url or None,
                       cover_rev=int(time.time() * 1000))


def reset_cover(track_id: str) -> dict[str, Any]:
    """埋め込みの画像があればそれに、なければ波形の絵に戻す。"""
    d = track_dir(track_id)
    for p in d.glob("cover.*"):
        p.unlink(missing_ok=True)
    orig = next(iter(d.glob("orig_cover.*")), None)
    if orig:
        orig.replace(d / f"cover{orig.suffix}")
        return update_meta(track_id, has_cover=True, cover_source="embedded", cover_store_url=None, cover_rev=int(time.time() * 1000))
    return update_meta(track_id, has_cover=False, cover_source=None, cover_store_url=None, cover_rev=int(time.time() * 1000))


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
