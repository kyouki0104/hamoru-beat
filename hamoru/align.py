"""時間のない歌詞 → LRC（v1.3・DEVLOG #57）。align_worker を別プロセスで動かして結果をまとめる。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unicodedata
from pathlib import Path

from . import library
from .config import MODELS_DIR, PROJECT_ROOT

_running: set[str] = set()
_lock = threading.Lock()
_BRACKET_ONLY = re.compile(r"^[\[\(（【].*[\]\)）】]$")
# 歌われない「スタッフの行」（作詞：○○ など）。合わせる対象に入れると、最初の歌詞の時間が後ろにずれる（DEVLOG #65）
_CREDIT = re.compile(
    r"^\s*(作词|作曲|编曲|作詞|編曲|词|詞|曲|制作人|制作|製作|监制|監製|出品|发行|發行|混音|母带|母帶|录音|錄音|录音师|和声|和聲|"
    r"吉他|贝斯|貝斯|鼓|键盘|鍵盤|弦乐|弦樂|演唱|原唱|翻唱|歌手|配唱|人声|人聲|OP|SP|ISRC|"
    r"lyrics?|lyricist|music|composer|composed|arranger|arranged|producer|produced|mix(?:ing|ed)?|master(?:ing|ed)?|vocals?)"
    r"(\s*(制作|编辑|監督|监督|by))?\s*[:：]", re.IGNORECASE)


def available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("stable_whisper") is not None
    except Exception:
        return False


_HEAD_COLON = re.compile(r"^[^\s:：]{1,8}\s*[:：]")


def _split(text: str) -> tuple[list[str], list[str]]:
    """歌詞を「歌う行」と「スタッフの行」に分ける。

    スタッフの行：①作詞・編曲などの決まった役割で始まり「：」が続く行（どこにあっても）
    ②歌詞の先頭にかたまっている「短い見出し：」の行（「封面：」「出品：」など、役割の一覧にないものも）
    """
    sung, credits, head = [], [], True
    for line in (text or "").replace("\ufeff", "").splitlines():
        line = re.sub(r"\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?\]", "", line).strip()
        if not line or _BRACKET_ONLY.match(line) or re.match(r"^\[(ti|ar|al|by|offset|length):", line, re.I):
            continue
        if _CREDIT.match(line) or (head and _HEAD_COLON.match(line)):
            credits.append(line)
            continue
        head = False
        sung.append(line)
    return sung, credits


def clean_lines(text: str) -> list[str]:
    """歌う行だけを取り出す。時刻タグ・空行・「[Chorus]」のような見出し・スタッフの行は外す。"""
    return _split(text)[0]


def credit_lines(text: str) -> list[str]:
    """「編曲：○○」のようなスタッフの行（歌われないので時間合わせには使わず、歌詞の先頭に残す）。"""
    return _split(text)[1]


def guess_language(lines: list[str]) -> str | None:
    s = "".join(lines)
    if re.search(r"[぀-ヿ]", s):
        return "ja"
    if re.search(r"[가-힯]", s):
        return "ko"
    if re.search(r"[一-鿿]", s):
        return "zh"
    if re.search(r"[A-Za-z]", s):
        return "en"
    return None


def fmt_time(t: float) -> str:
    t = max(0.0, t)
    m = int(t // 60)
    return f"{m:02d}:{t - m * 60:05.2f}"


def to_lrc(lines: list[str], segments: list[dict], meta: dict | None = None, credits: list[str] | None = None,
           trans: dict[str, str] | None = None) -> str:
    """行ごとの開始時刻で LRC を作る。行と区切りの数が合わないときは文字の並びで対応付ける。"""
    starts = map_starts(lines, segments)
    head = []
    if meta:
        if meta.get("title"):
            head.append(f"[ti:{meta['title']}]")
        if meta.get("artist"):
            head.append(f"[ar:{meta['artist']}]")
        head.append("[by:Hamoru Beat（AI で時間合わせ）]")
    prev = 0.0
    body = []
    # スタッフの行は 0 秒から 0.01 秒ずつ並べて先頭に表示する（作者「編曲などの情報は残してよい」・DEVLOG #65）
    first = starts[0] if starts and starts[0] is not None else 0.0
    for i, c in enumerate(credits or []):
        body.append(f"[{fmt_time(min(i * 0.01, max(0.0, first - 0.05)))}]{c}")
    for i, (line, st) in enumerate(zip(lines, starts)):
        # 時間が逆戻りしないように。同じ時刻だと、読むときに前の行の訳とみなされるので 0.01 秒ずらす
        st = max(st if st is not None else prev, round(prev + 0.01, 2) if i else prev)
        body.append(f"[{fmt_time(st)}]{line}")
        if trans and trans.get(line):  # 同じ時刻の 2 行目は訳とみなされる
            body.append(f"[{fmt_time(st)}]{trans[line]}")
        prev = st
    return "\n".join(head + body) + "\n"


def _norm(s: str) -> str:
    return re.sub(r"\W+", "", unicodedata.normalize("NFKC", s or "").lower())


def map_starts(lines: list[str], segments: list[dict]) -> list[float | None]:
    if len(segments) == len(lines):
        return [s["start"] for s in segments]
    # 数が違うとき：区切りの文字を順につなげ、各行の最初の文字がどの区切りに入るかで時刻を決める
    seg_chars: list[tuple[str, float]] = []
    for s in segments:
        n = _norm(s["text"]) or " "
        dur = max(0.01, s["end"] - s["start"])
        for i, ch in enumerate(n):
            seg_chars.append((ch, s["start"] + dur * i / len(n)))
    out: list[float | None] = []
    pos = 0
    for line in lines:
        n = _norm(line)
        out.append(seg_chars[min(pos, len(seg_chars) - 1)][1] if seg_chars else None)
        pos += len(n)
    return out


def fits(starts: list[float | None]) -> bool:
    """合わせた結果が使えるか。声と歌詞が合わないと、多くの行が同じ時刻に固まる（DEVLOG #115）。"""
    t = [s for s in starts if s is not None]
    if len(t) < 2 or len(t) < len(starts) * 0.7:
        return False
    stuck = sum(1 for a, b in zip(t, t[1:]) if b - a < 0.05)
    return stuck <= max(1, len(t) * 0.3)


def vocal_path(track_id: str) -> Path | None:
    for stem in ("lead",):
        p = library.stem_path(track_id, stem)
        if p.exists():
            return p
    return library.source_path(track_id)


def start(track_id: str, text: str, device: str | None = None, trans: dict[str, str] | None = None) -> dict:
    """時間合わせを裏で始める。進み具合は meta.align に書く。"""
    lines = clean_lines(text)
    if len(lines) < 2:
        raise ValueError("歌詞が短すぎます（2 行以上を入れてください）")
    if not available():
        from .config import AI_PARTS_HINT
        raise RuntimeError("AI で時間を合わせる部品が入っていません。" + AI_PARTS_HINT)
    audio = vocal_path(track_id)
    if not audio:
        raise FileNotFoundError("ボーカルの音声が見つかりません")
    with _lock:
        if track_id in _running:
            raise RuntimeError("この曲は時間合わせの途中です")
        _running.add(track_id)
    credits = credit_lines(text)
    (library.track_dir(track_id) / "lyrics_plain.txt").write_text("\n".join(credits + lines), encoding="utf-8")
    library.update_meta(track_id, has_plain_lyrics=True, align={"status": "running", "progress": 1, "step": "準備中"})
    threading.Thread(target=_run, args=(track_id, lines, str(audio), device, credits, trans), daemon=True, name=f"align-{track_id}").start()
    return library.read_meta(track_id)["align"]


def _run(track_id: str, lines: list[str], audio: str, device: str | None, credits: list[str] | None = None,
         trans: dict[str, str] | None = None) -> None:
    try:
        # 分離の worker が GPU を使ったまま休んでいたら返してもらう（RTX 2060 など 6GB でも動くように）
        from . import separation

        if separation.queue_size() == 0:
            separation.stop_worker()
        req = {"lines": lines, "audio": audio, "language": guess_language(lines), "device": device,
               "cache_dir": str(MODELS_DIR / "whisper")}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(req, f, ensure_ascii=False)
            req_path = f.name
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen([sys.executable, "-m", "hamoru.align_worker", req_path], cwd=str(PROJECT_ROOT),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", env=env, creationflags=flags)
        result = None
        tail: list[str] = []
        for line in proc.stdout:
            if not line.startswith("@@"):
                tail = (tail + [line.rstrip()])[-8:]
                continue
            msg = json.loads(line[2:])
            if msg.get("error"):
                library.update_meta(track_id, align={"status": "error", "error": msg["error"]})
            elif msg.get("done"):
                result = msg
            elif "progress" in msg:
                library.update_meta(track_id, align={"status": "running", "progress": msg["progress"], "step": msg.get("step", "")})
        proc.wait()
        Path(req_path).unlink(missing_ok=True)
        if result is None:
            if library.read_meta(track_id).get("align", {}).get("status") != "error":
                library.update_meta(track_id, align={"status": "error", "error": "時間合わせが途中で止まりました：" + " / ".join(tail[-3:])})
            return
        if not fits(map_starts(lines, result["segments"])):
            library.update_meta(track_id, align={"status": "error", "error": "歌詞と声がうまく合いませんでした。歌詞がこの曲のものか確かめてください（元の歌詞はそのままです）"})
            return
        meta = library.read_meta(track_id)
        lrc_text = to_lrc(lines, result["segments"], meta, credits, trans)
        library.lyrics_path(track_id).write_text(lrc_text, encoding="utf-8")
        library.update_meta(track_id, has_lyrics=True, lyrics_source="ai-align",
                            align={"status": "done", "seconds": result.get("seconds"), "model": result.get("model"),
                                   "device": result.get("device"), "lines": len(lines)})
    except Exception as e:
        library.update_meta(track_id, align={"status": "error", "error": str(e)[:300]})
    finally:
        try:  # 合わなかったときは「校正済み」にしない（歌詞は元のまま）
            m = library.read_meta(track_id)
            if m.get("calibrated") and (m.get("align") or {}).get("status") == "error":
                before = library.track_dir(track_id) / "lyrics_before.lrc"
                if before.exists() and before.read_bytes() == library.lyrics_path(track_id).read_bytes():
                    before.unlink()
                    library.update_meta(track_id, calibrated=False)
        except (OSError, ValueError):
            pass
        with _lock:
            _running.discard(track_id)
