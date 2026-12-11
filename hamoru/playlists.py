"""歌単（プレイリスト）（v1.3・DEVLOG #64）。data/playlists.json に保存する。1 曲は何個の歌単にも入れられる。"""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any

from .config import DATA_DIR

PATH = DATA_DIR / "playlists.json"
_lock = threading.Lock()


def _load() -> list[dict[str, Any]]:
    if PATH.exists():
        try:
            data = json.loads(PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []
    return []


def _save(items: list[dict[str, Any]]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PATH)


def list_all(existing_ids: set[str] | None = None) -> list[dict[str, Any]]:
    items = _load()
    if existing_ids is not None:  # 削除された曲は外して返す
        for p in items:
            p["tracks"] = [t for t in p.get("tracks", []) if t in existing_ids]
    return items


def _clean_name(name: str) -> str:
    name = (name or "").strip()[:40]
    if not name:
        raise ValueError("歌単の名前を入れてください")
    return name


def create(name: str) -> dict[str, Any]:
    with _lock:
        items = _load()
        name = _clean_name(name)
        if any(p["name"] == name for p in items):
            raise ValueError("同じ名前の歌単があります")
        p = {"id": uuid.uuid4().hex[:10], "name": name, "tracks": [], "created_at": time.time()}
        items.append(p)
        _save(items)
        return p


def _find(items: list[dict], pid: str) -> dict:
    for p in items:
        if p["id"] == pid:
            return p
    raise KeyError("歌単が見つかりません")


def rename(pid: str, name: str) -> dict[str, Any]:
    with _lock:
        items = _load()
        name = _clean_name(name)
        if any(p["name"] == name and p["id"] != pid for p in items):
            raise ValueError("同じ名前の歌単があります")
        p = _find(items, pid)
        p["name"] = name
        _save(items)
        return p


def delete(pid: str) -> None:
    with _lock:
        items = [p for p in _load() if p["id"] != pid]
        _save(items)


def edit_tracks(pid: str, add: list[str] = (), remove: list[str] = ()) -> dict[str, Any]:
    with _lock:
        items = _load()
        p = _find(items, pid)
        tracks = [t for t in p.get("tracks", []) if t not in set(remove)]
        for t in add:
            if t not in tracks:
                tracks.append(t)
        p["tracks"] = tracks
        _save(items)
        return p


def remove_track_everywhere(track_id: str) -> None:
    with _lock:
        items = _load()
        changed = False
        for p in items:
            if track_id in p.get("tracks", []):
                p["tracks"].remove(track_id)
                changed = True
        if changed:
            _save(items)
