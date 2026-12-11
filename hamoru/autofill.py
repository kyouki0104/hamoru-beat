"""分離が終わった曲に、歌詞とジャケットを付ける（v1.3・DEVLOG #48 #56）。

順番（作者が決めたルール）：
  1. 曲名とアーティスト名で探す。完全に一致する候補だけを使う
  2. 時間付き歌詞（長さも合う）があればそのまま使い、ジャケットも付ける
  3. 時間付きがなければ、歌詞の文字だけを借りて AI で時間を合わせ、LRC を作る
"""

from __future__ import annotations

import time

from . import align, library, lyrics as lrc, match
from .config import load_settings


def apply_candidate(track_id: str, cand_id: str, cover_url: str = "", use_lyrics: bool = True,
                    use_cover: bool = True, overwrite_lyrics: bool = True, artist: str = "",
                    mode: str = "auto", cand_duration: float | None = None, store_url: str = "",
                    cover_source: str = "online") -> dict:
    """候補の歌詞・ジャケットを曲に付ける。

    mode: "synced" 時間付きをそのまま／"align" 文字だけ使って AI で時間合わせ／"auto" 長さが合えば synced、違えば align
    """
    done: dict = {"lyrics": None, "cover": False, "artist": None}
    meta = library.read_meta(track_id)
    if artist and not (meta.get("artist") or "").strip():
        library.update_meta(track_id, artist=artist)
        done["artist"] = artist
    if use_cover and cover_url:
        data, ext = match.fetch_cover(cover_url)
        library.set_cover(track_id, data, ext, source=cover_source or "online",
                          store_url=store_url if match.store_url_allowed(store_url) else "")
        done["cover"] = True
    if use_lyrics and cand_id.startswith("lrclib:"):
        lp = library.lyrics_path(track_id)
        if lp.exists() and not overwrite_lyrics:
            return done
        text = match.fetch_lyrics(cand_id)
        if not text:
            return done
        timed = bool(lrc.parse_lrc(text).lines)
        d = meta.get("duration")
        if mode == "auto":
            mode = "synced" if timed and (not d or not cand_duration or abs(cand_duration - d) <= match.AUTO_DURATION_TOLERANCE) else "align"
        if mode == "synced" and timed:
            lp.write_text(text, encoding="utf-8")
            library.update_meta(track_id, has_lyrics=True, lyrics_source=cand_id)
            done["lyrics"] = "synced"
        else:
            if align.available():
                align.start(track_id, text)
                done["lyrics"] = "aligning"
            else:
                (library.track_dir(track_id) / "lyrics_plain.txt").write_text("\n".join(align.clean_lines(text)), encoding="utf-8")
                library.update_meta(track_id, has_plain_lyrics=True, lyrics_source=cand_id)
                done["lyrics"] = "plain"
    return done


def auto_fill(track_id: str) -> dict:
    s = load_settings()
    if not s.get("auto_match", True):
        return {"status": "off"}
    meta = library.read_meta(track_id)
    if not (meta.get("artist") or "").strip():
        res = {"status": "need_artist"}  # 完全一致で選ぶので、アーティスト名がないと自動にはしない
        library.update_meta(track_id, match=res)
        return res
    t0 = time.perf_counter()
    try:
        cands = match.find(meta.get("title", ""), meta.get("artist", ""), meta.get("duration"))
    except Exception as e:
        res = {"status": "error", "error": str(e)[:200]}
        library.update_meta(track_id, match=res)
        return res
    plan = match.choose(cands, meta.get("duration"))
    res: dict = {"status": "none" if not cands else "candidates", "count": len(cands)}
    # ジャケットは歌詞とは別に：完全一致のものがあれば付ける（埋め込みのジャケットがある曲はそのまま）
    cover = match.exact_cover(cands)
    if cover and not meta.get("has_cover") and not (plan and plan[1].cover_url):
        try:
            data, ext = match.fetch_cover(cover.cover_url)
            library.set_cover(track_id, data, ext, source=cover.cover_source or "online",
                              store_url=cover.store_url if match.store_url_allowed(cover.store_url) else "")
            res["cover"] = True
        except Exception:
            pass
    if plan:
        how, pick = plan
        try:
            done = apply_candidate(
                track_id, pick.id, pick.cover_url,
                use_lyrics=not library.lyrics_path(track_id).exists(),  # 自分で入れた歌詞は上書きしない
                use_cover=not meta.get("has_cover"),  # 埋め込みのジャケットがあればそのまま
                overwrite_lyrics=False, mode=how, cand_duration=pick.duration,
                store_url=pick.store_url, cover_source=pick.cover_source,
            )
            res = {"status": "applied", "count": len(cands), "picked": pick.to_dict(), "applied": done, "how": how}
        except Exception as e:
            res = {"status": "error", "error": str(e)[:200], "count": len(cands)}
    res["seconds"] = round(time.perf_counter() - t0, 1)
    library.update_meta(track_id, match=res)
    return res
