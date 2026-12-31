"""いつ・どの曲を・どれだけ流したか（v2.0 の「最近再生」「再生ランキング」・DEVLOG #114）。data/plays.json だけに残る。"""

from __future__ import annotations

import datetime
import json
import threading
import time
from typing import Any

from . import config

PATH = config.DATA_DIR / "plays.json"
COUNT_SEC, SAVE_SEC, KEEP_DAYS = 10.0, 15.0, 400
_lock = threading.Lock()
_data: dict[str, Any] | None = None
_run: dict[str, Any] = {"key": None, "sec": 0.0, "at": 0.0, "counted": False, "saved": 0.0, "dirty": False}


def _load() -> dict[str, Any]:
    global _data
    if _data is None:
        try:
            d = json.loads(PATH.read_text(encoding="utf-8"))
            _data = {"days": dict(d["days"]), "last": dict(d["last"])}
        except (OSError, ValueError, KeyError, TypeError):
            _data = {"days": {}, "last": {}}
    return _data


def flush() -> None:
    with _lock:
        if not _run["dirty"]:
            return
        d = _load()
        for k in sorted(d["days"])[:-KEEP_DAYS]:
            del d["days"][k]
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(PATH)
        _run["dirty"] = False


def tick(engine: Any, now: float | None = None) -> None:
    """曲送りの見張りから、続けて呼ばれる。10 秒（短い曲は半分）流れたら 1 回と数える。"""
    now = time.monotonic() if now is None else now
    tid = engine.track_id
    dt, _run["at"] = now - _run["at"], now
    if not tid or ":" in tid:
        _run["key"] = None
    else:
        key = (tid, engine._load_no)
        if key != _run["key"]:
            _run.update(key=key, sec=0.0, counted=False)
        elif engine.ended:  # もう一度流したら、また 1 回
            _run.update(sec=0.0, counted=False)
        elif engine.playing and 0 < dt < 2:
            length = engine.length / (engine.sr or 48000)
            with _lock:
                d = _load()
                day = d["days"].setdefault(datetime.date.today().isoformat(), {})
                row = day.setdefault(tid, [0, 0.0])
                row[1] = round(row[1] + dt, 2)
                _run["sec"] += dt
                if not _run["counted"] and _run["sec"] >= min(COUNT_SEC, length / 2):
                    row[0] += 1
                    d["last"][tid] = time.time()
                    _run["counted"] = True
                _run["dirty"] = True
    if _run["dirty"] and now - _run["saved"] > SAVE_SEC:
        _run["saved"] = now
        flush()


def view() -> dict[str, Any]:
    """{曲: {n, sec, n7, sec7, last}}。n7 は今日を入れて 7 日分。"""
    since = (datetime.date.today() - datetime.timedelta(days=6)).isoformat()
    out: dict[str, Any] = {}
    with _lock:
        d = _load()
        for day, rows in d["days"].items():
            for tid, (n, sec) in rows.items():
                o = out.setdefault(tid, {"n": 0, "sec": 0.0, "n7": 0, "sec7": 0.0, "last": d["last"].get(tid, 0)})
                o["n"] += n
                o["sec"] += sec
                if day >= since:
                    o["n7"] += n
                    o["sec7"] += sec
    return {k: {**v, "sec": round(v["sec"]), "sec7": round(v["sec7"])} for k, v in out.items() if v["n"]}


def forget(track_id: str) -> None:
    with _lock:
        d = _load()
        d["last"].pop(track_id, None)
        for rows in d["days"].values():
            rows.pop(track_id, None)
        _run["dirty"] = True
