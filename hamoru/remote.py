"""スマホのリモコン（v2.5・DEVLOG #98）。同じ Wi-Fi のスマホのブラウザから、曲送り・メインボーカル・音量・歌詞。

- 既定はオフ。オンの間だけ、アプリ本体（127.0.0.1:17890）とは別の小さなサーバーを開く。本体の API は LAN に出ない。
- 6 けたの番号で組にする。番号は 10 分で切れ、使うか 5 回間違えると新しくなる。
- 組にしたスマホには長い合い鍵を渡し、こちらにはそのハッシュだけを残す（data/remote.json）。
- 家の中のアドレス以外からの接続と、知らない Host 名（DNS リバインディング）は断る。
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import secrets
import socket
import threading
import time
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from . import background, config, jukebox, library, player, qr

log = logging.getLogger("hamoru.remote")
PATH = config.DATA_DIR / "remote.json"
PORT = int(os.environ.get("HAMORU_REMOTE_PORT", 17891))
CODE_SEC, TRIES, WAIT_SEC, MAX_DEVICES = 600, 5, 30, 10
ACTS = {"play", "prev", "next", "lead", "backing", "inst"}
_lock = threading.RLock()


# ---------- 組になったスマホ ----------
def _devices() -> list[dict[str, Any]]:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict) and x.get("hash")]
    except (OSError, ValueError, TypeError):
        return []


def _save(d: list[dict[str, Any]]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PATH)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def forget(device_id: str | None = None) -> None:
    with _lock:
        _save([d for d in _devices() if device_id is not None and d["id"] != device_id])


class Pairing:
    def __init__(self) -> None:
        self.code, self.until, self.bad, self.wait_until = "", 0.0, 0, 0.0

    def renew(self) -> str:
        self.code, self.until, self.bad = f"{secrets.randbelow(10 ** 6):06d}", time.monotonic() + CODE_SEC, 0
        return self.code

    def current(self) -> str:
        with _lock:
            return self.code if self.code and time.monotonic() < self.until else self.renew()

    def pair(self, code: str, name: str) -> str:
        with _lock:
            now = time.monotonic()
            if now < self.wait_until:
                raise HTTPException(429, "wait")
            ok = bool(self.code) and now < self.until and secrets.compare_digest(self.code.encode(), code.strip().encode())
            if not ok:
                self.bad += 1
                if self.bad >= TRIES:
                    self.wait_until = now + WAIT_SEC
                    self.renew()
                raise HTTPException(403, "code")
            self.renew()
            token = secrets.token_urlsafe(32)
            _save([*_devices(), {"id": secrets.token_hex(4), "name": name.strip()[:40] or "Phone", "hash": _hash(token),
                                 "at": time.time()}][-MAX_DEVICES:])
            return token


pairing = Pairing()


# ---------- スマホに見せるもの ----------
app = FastAPI(title="Hamoru Beat Remote", docs_url=None, redoc_url=None, openapi_url=None)
hosts: set[str] = set()


@app.middleware("http")
async def _guard(request: Request, call_next):  # noqa: ANN001, ANN202
    try:
        ip = ipaddress.ip_address(request.client.host)
        near = ip.is_loopback or (ip.is_private and not ip.is_unspecified)
    except (ValueError, AttributeError):
        near = False
    if not near or request.headers.get("host", "") not in hosts:
        return JSONResponse({"detail": "forbidden"}, 403)
    r = await call_next(request)
    r.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                      "X-Frame-Options": "DENY",
                      "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob:; base-uri 'none'; form-action 'none'"})
    return r


def _auth(request: Request) -> None:
    h = request.headers.get("authorization", "")
    mine = _hash(h[7:]) if h.startswith("Bearer ") else ""
    if not any(secrets.compare_digest(mine, d["hash"]) for d in _devices()):
        raise HTTPException(401, "pair")


class PairBody(BaseModel):
    code: str
    name: str = ""


class ActBody(BaseModel):
    action: str


class VolBody(BaseModel):
    value: float


@app.get("/")
def page() -> FileResponse:
    return FileResponse(config.WEB_DIR / "remote.html")


@app.get("/remote.js")
def js() -> FileResponse:
    return FileResponse(config.WEB_DIR / "assets" / "remote.js", media_type="text/javascript")


@app.get("/remote.css")
def css() -> FileResponse:
    return FileResponse(config.WEB_DIR / "assets" / "remote.css")


@app.get("/hello")
def hello() -> dict:
    return {"lang": config.load_settings()["ui_lang"]}


@app.post("/pair")
def pair(body: PairBody) -> dict:
    return {"token": pairing.pair(body.code, body.name)}


@app.get("/state")
def state(request: Request) -> dict:
    _auth(request)
    st, p, s = player.engine.status(), jukebox.box.prefs(), config.load_settings()
    out: dict[str, Any] = {"track_id": None, "playing": st["playing"], "time": st["time"], "duration": st["duration"], "stems": st["stems"],
                           "muted": p["muted"], "volume": p["master"], "can_volume": s["remote"]["volume"], "locked": bool(jukebox.box.hold)}
    try:
        m = library.read_meta(st["track_id"] or "")
        out.update(track_id=m["id"], title=m.get("title", ""), artist=m.get("artist", ""), cover=m.get("cover_rev") or bool(m.get("has_cover")),
                   offset=float(m.get("lyric_offset") or 0))
    except (OSError, ValueError):
        pass
    out["queue"] = [{"title": q["title"], "artist": q["artist"]} for q in jukebox.box.state()["queue"][:20]]
    return out


@app.get("/lyrics")
def lyrics(request: Request) -> dict:
    _auth(request)
    from .server import _relay_lyrics

    try:
        ly = _relay_lyrics(player.engine.track_id or "")
    except (OSError, ValueError):
        return {"lines": [], "offset": 0, "track_id": None}
    return {"lines": ly["lines"], "offset": ly["offset"], "track_id": ly["track_id"]}


@app.get("/cover")
def cover(request: Request):  # noqa: ANN201
    _auth(request)
    try:
        p = library.cover_path(player.engine.track_id or "")
    except ValueError:
        p = None
    if not p:
        raise HTTPException(404)
    return FileResponse(p)


@app.post("/act")
def act(body: ActBody, request: Request) -> dict:
    _auth(request)
    if body.action not in ACTS:
        raise HTTPException(400, "action")
    try:
        if body.action == "backing":
            jukebox.box.set_prefs({"muted": {"backing": not jukebox.box.prefs()["muted"].get("backing", False)}})
        else:
            background.act(body.action)
    except (jukebox.NoTrack, ValueError) as e:
        raise HTTPException(409, str(e))
    return state(request)


@app.post("/volume")
def volume(body: VolBody, request: Request) -> dict:
    _auth(request)
    if not config.load_settings()["remote"]["volume"]:
        raise HTTPException(403, "volume")
    jukebox.box.set_prefs({"master": min(1.0, body.value)})
    return state(request)


# ---------- 開け閉め ----------
def addresses() -> list[str]:
    """この PC の、家の中のアドレス（ふだん使っているものが先頭）。"""
    out: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # どこにも送らない。使われる出口を調べるだけ
            out.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        out += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    ok = lambda a: (i := ipaddress.ip_address(a)).is_private and not i.is_loopback and not i.is_link_local  # noqa: E731
    return [a for a in dict.fromkeys(out) if ok(a)]


class Remote:
    def __init__(self) -> None:
        self.server: uvicorn.Server | None = None
        self.thread: threading.Thread | None = None
        self.address, self.port, self.error = "", 0, ""

    def start(self, address: str | None = None, port: int = PORT) -> None:
        with _lock:
            self.stop()
            self.error = ""
            a = address or next(iter(addresses()), None)
            if not a:
                self.error = "Wi-Fi・LAN につながっていません"
                return
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.bind((a, port))
            except OSError:
                sock.close()
                self.error = f"ポート {port} を別のアプリが使っています"
                return
            port = sock.getsockname()[1]
            hosts.clear()
            hosts.add(f"{a}:{port}")
            self.address, self.port = a, port
            self.server = uvicorn.Server(uvicorn.Config(app, log_level="warning", log_config=None, lifespan="off",
                                                        proxy_headers=False, server_header=False, timeout_graceful_shutdown=1))
            self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [sock]}, daemon=True, name="hamoru-remote")
            self.thread.start()

    def stop(self) -> None:
        with _lock:
            s, t = self.server, self.thread
            self.server = self.thread = None
            hosts.clear()
            if s:
                s.should_exit = True
                t.join(4)

    def status(self) -> dict[str, Any]:
        on = bool(self.thread and self.thread.is_alive())
        url = f"http://{self.address}:{self.port}/" if on else ""
        code = pairing.current() if on else ""
        return {"on": config.load_settings()["remote"]["on"], "running": on, "url": url, "code": code, "error": self.error,
                "volume": config.load_settings()["remote"]["volume"], "qr": qr.svg(f"{url}#{code}") if on else "",
                "devices": [{k: d.get(k) for k in ("id", "name", "at")} for d in _devices()]}

    def apply(self, on: bool) -> None:
        self.start() if on else self.stop()


remote = Remote()
