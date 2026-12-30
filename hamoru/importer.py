"""分離済みの曲をライブラリに取り込む（DEVLOG #91）。

作者やユーザーが自分で用意した 伴奏・メインボーカル・ハモリ・歌詞（LRC）・ジャケットを 1 曲にまとめる。
分離はしない。必要なのは伴奏だけで、ほかはなくてもよい。
"""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import library, lyrics as lrc, match
from .config import LIBRARY_DIR, MAX_DURATION_SEC, ensure_dirs

BAD_AUDIO = "この音声は読み込めませんでした。WAV・FLAC・MP3 にしてからもう一度試してください"
LENGTH_GAP = 1.0  # 伴奏と声の長さがこれ以上ちがうと知らせる（秒）
_fill_lock = threading.Lock()  # まとめて取り込んだとき、ネット検索は 1 曲ずつ


def decode_text(data: bytes) -> str:
    """LRC の文字コードを見分ける。中国語の LRC は GBK、日本語は Shift_JIS のことがある。"""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        text = data.decode("cp932")
        # GBK を Shift_JIS として読むと半角カナだらけになる。かなが普通に出ていれば日本語とみなす
        if any("\u3041" <= c <= "\u30fa" for c in text) and not any("\uff61" <= c <= "\uff9f" for c in text):
            return text
    except UnicodeDecodeError:
        pass
    return data.decode("gb18030", errors="replace")


def _to_wav(src: Path, dst: Path) -> float:
    """再生側は WAV を読むので、ほかの形式は WAV にする。長さ（秒）を返す。"""
    import soundfile as sf

    try:
        info = sf.info(str(src))
    except Exception:
        _ffmpeg(src, dst)
        info = sf.info(str(dst))
    else:
        if info.format in ("WAV", "WAVEX"):
            shutil.copy2(src, dst)
        elif info.duration <= MAX_DURATION_SEC:
            data, sr = sf.read(str(src), dtype="float32", always_2d=True)
            sf.write(str(dst), data, sr, subtype="PCM_24" if "24" in info.subtype else "PCM_16")
    if info.frames <= 0:
        raise ValueError(BAD_AUDIO)
    if info.duration > MAX_DURATION_SEC:
        raise ValueError(f"曲が長すぎます（{info.duration / 60:.1f}分）。10分以内の音源にしてください")
    return float(info.duration)


def _ffmpeg(src: Path, dst: Path) -> None:
    """soundfile で読めない M4A・AAC は、パソコンに ffmpeg があれば変換する。"""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise ValueError(BAD_AUDIO)
    r = subprocess.run([exe, "-v", "error", "-y", "-i", str(src), "-vn", "-c:a", "pcm_s16le", str(dst)],
                       stdin=subprocess.DEVNULL, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not dst.exists():
        raise ValueError(BAD_AUDIO)


def import_track(stems: dict[str, Path], title: str, artist: str = "", lyric: bytes | None = None,
                 cover: bytes | None = None) -> dict:
    """1 曲を取り込む。meta.json を最後に書くので、途中で失敗しても一覧には出ない。"""
    if "inst" not in stems:
        raise ValueError("伴奏のファイルを選んでください")
    title = title.strip()
    if not title:
        raise ValueError("曲名を入れてください")
    ext = None
    if cover:
        if len(cover) > match.MAX_COVER_BYTES:
            raise ValueError("画像が大きすぎます（8MB まで）")
        ext = match.image_ext(cover)
        if not ext:
            raise ValueError("JPG・PNG・WebP の画像を選んでください")
    from .cover import read_tags

    warnings: list[str] = []
    ensure_dirs()
    track_id = uuid.uuid4().hex[:12]
    d = LIBRARY_DIR / track_id
    d.mkdir(parents=True)
    try:
        lengths = {s: _to_wav(p, d / f"{s}.wav") for s, p in stems.items()}
        if max(lengths.values()) - min(lengths.values()) > LENGTH_GAP:
            warnings.append("伴奏と声の長さがちがいます。ずれて聞こえるときは、ファイルの組み合わせを確かめてください")
        source = "user"
        if not cover:  # 選ばれていなければ、音声に埋め込まれた画像を使う
            for p in stems.values():
                tags = read_tags(p)
                artist = artist or tags["artist"] or ""
                if tags["cover"] and not cover:
                    cover, ext, source = tags["cover"], tags["cover_ext"], "embedded"
        if cover:
            (d / f"cover{ext}").write_bytes(cover)
        meta = {
            "id": track_id, "title": title, "artist": artist.strip(), "created_at": time.time(),
            "has_cover": bool(cover), "cover_source": source if cover else None,
            "status": "done", "progress": 100, "step": "完了",
            "stems": [s for s in library.STEM_NAMES if s in stems],
            "options": {"mode": "import"}, "duration": round(max(lengths.values()), 2),
        }
        if lyric:
            text = decode_text(lyric)
            if lrc.parse_lrc(text).lines:
                (d / "lyrics.lrc").write_text(text, encoding="utf-8")
                meta["has_lyrics"] = True
            elif text.strip():
                (d / "lyrics_plain.txt").write_text("\n".join(lrc.plain_to_lines(text)), encoding="utf-8")
                meta["has_plain_lyrics"] = True
                warnings.append("歌詞に時間が入っていないため、文字だけ保存しました。再生画面で時間を合わせられます")
        try:
            from .analysis import analyze_file

            meta["key"] = analyze_file(str(d / "inst.wav")).to_dict()
        except Exception as e:
            meta.update(key=None, key_error=str(e))
        library.write_meta(track_id, meta)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    return {"track": meta, "warnings": warnings}


def fill_missing(track_id: str) -> None:
    """足りない歌詞・ジャケットだけを、分離した曲と同じ決まりで探す（設定でオフにできる）。"""
    meta = library.read_meta(track_id)
    if meta.get("has_cover") and (meta.get("has_lyrics") or meta.get("has_plain_lyrics")):
        return

    def work() -> None:
        from .autofill import auto_fill

        with _fill_lock:
            try:
                auto_fill(track_id)
            except Exception:
                pass  # 見つからなくても、取り込みは終わっている

    threading.Thread(target=work, daemon=True, name="hamoru-import-fill").start()
