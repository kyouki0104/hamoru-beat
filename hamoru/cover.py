"""音声ファイルに埋め込まれたジャケット画像と曲名・アーティスト名を読む（v1.2・DEVLOG #23）。

ジャケットがない曲は、画面側で曲名から作った模様を表示する（v1.0 と同じ）。
読めないファイルや壊れたタグがあっても、分離そのものは止めない（すべて None を返す）。
"""

from __future__ import annotations

import base64
from pathlib import Path

try:
    import mutagen
    from mutagen.flac import Picture
except Exception:  # mutagen が入っていない環境でも動くようにする
    mutagen = None
    Picture = None


def _first(v):
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    return str(v).strip() if v else None


def read_tags(path: Path) -> dict:
    """ジャケット画像（bytes と拡張子）と、曲名・アーティスト名を返す。"""
    out = {"cover": None, "cover_ext": None, "title": None, "artist": None}
    if mutagen is None:
        return out
    try:
        f = mutagen.File(str(path))
    except Exception:
        return out
    if f is None or f.tags is None:
        return out
    tags = f.tags
    pic = None
    try:
        # MP3（ID3）
        if hasattr(tags, "getall"):
            frames = tags.getall("APIC")
            if frames:
                front = [fr for fr in frames if getattr(fr, "type", 3) == 3] or frames
                pic = (front[0].data, front[0].mime)
            out["title"] = _first(tags.get("TIT2"))
            out["artist"] = _first(tags.get("TPE1"))
        # FLAC
        if pic is None and getattr(f, "pictures", None):
            p = f.pictures[0]
            pic = (p.data, p.mime)
        # M4A / AAC
        if pic is None and "covr" in tags:
            c = tags["covr"][0]
            pic = (bytes(c), "image/png" if getattr(c, "imageformat", 13) == 14 else "image/jpeg")
        # OGG / OPUS
        if pic is None and Picture is not None and "metadata_block_picture" in tags:
            p = Picture(base64.b64decode(tags["metadata_block_picture"][0]))
            pic = (p.data, p.mime)
    except Exception:
        pass
    # 曲名・アーティスト（FLAC・OGG は "title"、M4A は "©nam"。形式によってはキーの書き方でエラーになるので1つずつ試す）
    for field, keys in (("title", ("title", "\xa9nam")), ("artist", ("artist", "\xa9ART"))):
        for k in keys:
            if out[field]:
                break
            try:
                out[field] = _first(tags.get(k))
            except Exception:
                continue
    if pic and pic[0] and len(pic[0]) < 15 * 1024 * 1024:
        out["cover"] = pic[0]
        out["cover_ext"] = ".png" if "png" in (pic[1] or "") else ".jpg"
    return out
