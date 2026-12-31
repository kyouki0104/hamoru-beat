"""主播の歌単（v2.3・DEVLOG #96）：歌える曲の一覧、分類、練習中・おすすめ・非公開の印、ランダムに 1 曲。

data/board.json に保存する。曲そのものはライブラリにあり、ここから外しても消えない。
曲名・歌手・ジャケットは、ライブラリの値（meta.json）をそのまま使う。
"""

from __future__ import annotations

import datetime
import json
import random
import re
import threading
import time
import uuid
from collections import deque
from typing import Any

from . import library
from .config import DATA_DIR

PATH = DATA_DIR / "board.json"
FLAGS = ("learn", "rec", "hide")
MAX_TAGS, TAG_LEN = 10, 20
_lock = threading.RLock()
_recent: deque[str] = deque(maxlen=50)  # 続けて同じ曲を引かないように


def _load() -> dict[str, Any]:
    d: Any = None
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        PATH.replace(PATH.with_suffix(".broken.json"))  # 壊れていたら残しておき、新しく始める
    d = d if isinstance(d, dict) else {}
    return {"name": str(d.get("name") or ""), "look": clean_look(d.get("look")), "items": [i for i in d.get("items", []) if isinstance(i, dict) and i.get("track_id")]}


def _save(d: dict[str, Any]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PATH)


def clean_tags(tags: list[str]) -> list[str]:
    out = list(dict.fromkeys(re.sub(r"\s+", " ", str(t)).strip()[:TAG_LEN] for t in tags))
    return [t for t in out if t][:MAX_TAGS]


def avatar_path():  # noqa: ANN201
    return image_path("avatar")


# ---------- 見た目と自己紹介（右側のパネル・#123） ----------
IMAGES = ("avatar", "logo", "bg")
MAX_VIDEO = 40 * 1024 * 1024
SCENES = ("sky", "day", "petal", "dusk", "aurora", "mist", "night", "img")
LOOK: dict[str, Any] = {"who": "", "bio": "", "scene": "sky", "skin": "plain", "move": True, "color": "", "dim": 45, "panel": 0, "x": 50, "y": 50}


def image_path(kind: str):  # noqa: ANN201
    return next(iter(DATA_DIR.glob(f"board_{kind}.*")), None)


def video_ext(data: bytes) -> str | None:
    if data[4:8] == b"ftyp":
        return ".mp4"
    return ".webm" if data[:4] == b"\x1a\x45\xdf\xa3" else None


def save_video(data: bytes) -> None:
    if len(data) > MAX_VIDEO:
        raise ValueError("背景の動画は 40 MB までです")
    for p in DATA_DIR.glob("board_bg.*"):
        p.unlink(missing_ok=True)
    (DATA_DIR / f"board_bg{video_ext(data)}").write_bytes(data)


def clean_look(d: Any) -> dict[str, Any]:
    """知らない項目や範囲の外の値は、もとの値に戻す。"""
    out = dict(LOOK)
    if not isinstance(d, dict):
        return out
    for k, n in (("who", 24), ("bio", 60)):
        out[k] = re.sub(r"\s+", " ", str(d.get(k) or "")).strip()[:n]
    if d.get("scene") in SCENES:
        out["scene"] = d["scene"]
    out["skin"] = "glass" if d.get("skin") == "glass" else "plain"
    out["move"] = d.get("move") is not False
    if re.fullmatch(r"#[0-9a-fA-F]{6}", str(d.get("color") or "")):
        out["color"] = d["color"].lower()
    for k, top in (("dim", 90), ("panel", 100), ("x", 100), ("y", 100)):
        v = d.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
            out[k] = round(max(0, min(top, v)))
    return out


def set_look(patch: dict[str, Any]) -> None:
    with _lock:
        d = _load()
        d["look"] = clean_look({**d["look"], **patch})
        _save(d)


MANUAL = ("title", "artist", "album")  # ライブラリにない曲（手で足した曲・#120）が持つ項目。track_id は "m-" で始まる


def is_manual(track_id: str) -> bool:
    return str(track_id).startswith("m-")


def add_manual(title: str, artist: str = "", tags: list[str] | None = None) -> str:
    """まだ伴奏のない曲を、曲名だけで歌単に入れる。同じ曲があれば、それを返す。"""
    if not title.strip():
        raise ValueError("曲名を入れてください")
    return add_manual_many([(title, artist)], tags)[0]


def add_manual_many(songs: list[tuple[str, str]], tags: list[str] | None = None) -> list[str]:
    """貼り付けた一覧をまとめて入れる（#121）。空の曲名は飛ばす。"""
    with _lock:
        d = _load()
        have = {(i.get("title"), i.get("artist", "")): i["track_id"] for i in d["items"] if is_manual(i["track_id"])}
        out = []
        for title, artist in songs:
            key = (title.strip()[:120], artist.strip()[:120])
            if not key[0]:
                continue
            if key not in have:
                have[key] = "m-" + uuid.uuid4().hex[:12]
                d["items"].append({"track_id": have[key], "title": key[0], "artist": key[1], "tags": clean_tags(tags or []), "added_at": time.time()})
            out.append(have[key])
        _save(d)
        return out


def view(tracks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """画面に渡す形。ライブラリから消えた曲は出さない。"""
    by = {t["id"]: t for t in (tracks if tracks is not None else library.list_tracks())}
    with _lock:
        d = _load()
    items = []
    for i in d["items"]:
        t = {**{f: i.get(f, "") for f in MANUAL}, "status": "manual"} if is_manual(i["track_id"]) else by.get(i["track_id"])
        if t:
            items.append({"track_id": i["track_id"], "tags": i.get("tags", []), "note": i.get("note", ""), "added_at": i.get("added_at", 0),
                          **{f: bool(i.get(f)) for f in FLAGS}, "title": t.get("title", ""), "artist": t.get("artist", ""),
                          "album": t.get("album", ""), "has_cover": bool(t.get("has_cover")), "duration": t.get("duration"),
                          "status": t.get("status", "done"), "manual": is_manual(i["track_id"])})
    tags: dict[str, int] = {}
    artists: dict[str, int] = {}
    for i in items:
        for t in i["tags"]:
            tags[t] = tags.get(t, 0) + 1
        artists[i["artist"]] = artists.get(i["artist"], 0) + 1
    a = avatar_path()
    logo, bg = image_path("logo"), image_path("bg")
    return {"name": d["name"], "look": d["look"], "logo": logo.stat().st_mtime_ns // 1_000_000 if logo else None,
            "bg": bg.stat().st_mtime_ns // 1_000_000 if bg else None, "bg_video": bool(bg and bg.suffix in (".mp4", ".webm")),
            "avatar": a.stat().st_mtime_ns // 1_000_000 if a else None, "items": items, "tags": tags, "artists": artists,
            "today": today(items)}


def today(items: list[dict[str, Any]], day: datetime.date | None = None) -> str | None:
    """今日のおすすめ。同じ日は同じ曲。おすすめの印がなければ全部から。"""
    pool = [i for i in items if i["rec"] and not i["hide"]] or [i for i in items if not i["hide"] and not i.get("manual")]
    if not pool:
        return None
    return pool[(day or datetime.date.today()).toordinal() % len(pool)]["track_id"]


def rename(name: str) -> None:
    with _lock:
        d = _load()
        d["name"] = name.strip()[:40]
        _save(d)


def add(track_ids: list[str], tags: list[str] | None = None) -> int:
    ok = {t["id"] for t in library.list_tracks()}
    with _lock:
        d = _load()
        have = {i["track_id"]: i for i in d["items"]}
        n = 0
        for t in dict.fromkeys(track_ids):
            if t not in ok:
                continue
            if t in have:  # もう入っている曲には分類だけ足す
                have[t]["tags"] = clean_tags([*have[t].get("tags", []), *(tags or [])])
                continue
            d["items"].append({"track_id": t, "tags": clean_tags(tags or []), "added_at": time.time()})
            n += 1
        _save(d)
        return n


def edit(track_ids: list[str], patch: dict[str, Any]) -> None:
    want = set(track_ids)
    with _lock:
        d = _load()
        for i in d["items"]:
            if i["track_id"] in want:
                for f in FLAGS:
                    if patch.get(f) is not None:
                        i[f] = bool(patch[f])
                if patch.get("tags") is not None:
                    i["tags"] = clean_tags(patch["tags"])
                if is_manual(i["track_id"]):
                    for f in MANUAL:
                        if patch.get(f) is not None and (f != "title" or str(patch[f]).strip()):
                            i[f] = str(patch[f]).strip()[:120]
                if patch.get("note") is not None:
                    i["note"] = str(patch["note"]).strip()[:200]
        _save(d)


def remove(track_ids: list[str]) -> None:
    gone = set(track_ids)
    with _lock:
        d = _load()
        d["items"] = [i for i in d["items"] if i["track_id"] not in gone]
        _save(d)


def order(track_ids: list[str] | None) -> None:
    """並べ替え。None なら入れた順に戻す。送られていない曲は後ろに残す。"""
    with _lock:
        d = _load()
        if track_ids is None:
            d["items"].sort(key=lambda i: i.get("added_at", 0))
        else:
            pos = {t: n for n, t in enumerate(track_ids)}
            d["items"].sort(key=lambda i: pos.get(i["track_id"], len(pos)))
        _save(d)


def rename_tag(old: str, new: str) -> None:
    """分類の名前を変える。空なら分類を消す（曲は残る）。"""
    with _lock:
        d = _load()
        for i in d["items"]:
            i["tags"] = clean_tags([new if t == old else t for t in i.get("tags", [])])
        _save(d)


def draw(tag: str = "", learn: bool = False, rng: random.Random | None = None) -> dict[str, Any] | None:
    """ランダムに 1 曲。非公開と、まだ分離中の曲は選ばない。最近引いた曲はできるだけ避ける。"""
    pool = [i for i in view()["items"] if not i["hide"] and i["status"] == "done"
            and (not tag or tag in i["tags"]) and (not learn or i["learn"])]
    if not pool:
        return None
    avoid = set(list(_recent)[-(len(pool) // 2):]) if len(pool) > 1 else set()
    pick = (rng or random).choice([i for i in pool if i["track_id"] not in avoid] or pool)
    _recent.append(pick["track_id"])
    return pick


# ---------- ジャケットの一括補完 ----------
class Filler:
    """ジャケットのない曲をまとめて探す。iTunes の回数の決まり（18 回/分）は match 側が守るので、1 曲ずつ間をあける。"""

    GAP = 4.0

    def __init__(self) -> None:
        self.state: dict[str, Any] = {"running": False, "done": 0, "total": 0, "found": 0}
        self._stop = threading.Event()

    def start(self, track_ids: list[str]) -> dict[str, Any]:
        with _lock:
            if self.state["running"]:
                return dict(self.state)
            self._stop.clear()
            self.state = {"running": bool(track_ids), "done": 0, "total": len(track_ids), "found": 0}
            if track_ids:
                threading.Thread(target=self._run, args=(track_ids,), daemon=True, name="hamoru-covers").start()
            return dict(self.state)

    def stop(self) -> None:
        self._stop.set()

    def _run(self, ids: list[str]) -> None:
        from . import match

        try:
            for n, t in enumerate(ids):
                if n and self._stop.wait(self.GAP):
                    break
                try:
                    m = library.read_meta(t)
                    if not m.get("has_cover") and (m.get("artist") or "").strip():
                        c = match.exact_cover(match.find(m.get("title", ""), m["artist"], m.get("duration")))
                        if c:
                            data, ext = match.fetch_cover(c.cover_url)
                            library.set_cover(t, data, ext, source=c.cover_source or "online",
                                              store_url=c.store_url if match.store_url_allowed(c.store_url) else "")
                            self.state["found"] += 1
                except Exception:  # noqa: BLE001  1 曲の失敗で止めない
                    pass
                self.state["done"] = n + 1
        finally:
            self.state["running"] = False


filler = Filler()
