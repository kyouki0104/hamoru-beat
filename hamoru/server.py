"""Hamoru Beat のローカルサーバー（FastAPI）。

http://127.0.0.1:17890/        アプリ本体
http://127.0.0.1:17890/live    配信用の歌詞オーバーレイ（OBS のブラウザソースに貼る）
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, library, lyrics as lrc, separation, translate
from .config import MODEL_PRESETS, SUPPORTED_EXT, WEB_DIR, ensure_dirs, load_settings, save_settings

app = FastAPI(title="Hamoru Beat", version=__version__)
ensure_dirs()
app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")


@app.middleware("http")
async def _no_stale_ui(request, call_next):
    """画面のファイル（HTML・CSS・JS）を毎回確認させる（v1.2）。

    アプリ画面（WebView2）が古い CSS を覚えたままになり、更新後も見た目が変わらないことがあったため（DEVLOG #27）。
    ローカルなので、毎回確認しても遅くならない。
    """
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/live") or path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.on_event("shutdown")
def _shutdown() -> None:
    separation.stop_worker()  # 常駐している分離ワーカーを止めて GPU メモリを返す（v1.1）


# ---------- ページ ----------
@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/live")
def live_page() -> FileResponse:
    return FileResponse(WEB_DIR / "live.html")


# ---------- システム・設定 ----------
_device_cache: dict | None = None


@app.get("/api/system")
def system() -> dict:
    global _device_cache
    if _device_cache is None:
        _device_cache = separation.detect_devices()
    s = load_settings()
    return {
        "version": __version__,
        "devices": _device_cache,
        "presets": {k: v["label"] for k, v in MODEL_PRESETS.items()},
        "translation_ready": bool(translate.api_key(s)),
        "queue": separation.queue_size(),
    }


def _public_settings(s: dict) -> dict:
    s = dict(s)
    key = s.pop("anthropic_api_key", None)
    s["has_api_key"] = bool(key)
    return s


@app.get("/api/settings")
def get_settings() -> dict:
    return _public_settings(load_settings())


@app.post("/api/settings")
async def post_settings(patch: dict[str, Any]) -> dict:
    s = save_settings(patch)
    await hub.broadcast({"type": "settings", "live": s.get("live", {})})
    return _public_settings(s)


# ---------- 曲ライブラリ ----------
@app.get("/api/tracks")
def tracks() -> list[dict]:
    return library.list_tracks()


@app.get("/api/tracks/{track_id}")
def track(track_id: str) -> dict:
    try:
        return library.read_meta(track_id)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "曲が見つかりません")


@app.delete("/api/tracks/{track_id}")
def delete(track_id: str) -> dict:
    library.delete_track(track_id)
    return {"ok": True}


@app.post("/api/separate")
async def separate(
    files: list[UploadFile] = File(...),
    mode: str = Form("harmony"),
    quality: str = Form("medium"),
    device: str = Form("auto"),
) -> dict:
    if mode not in ("harmony", "inst", "three"):
        raise HTTPException(400, "分離モードが正しくありません")
    if quality not in MODEL_PRESETS:
        raise HTTPException(400, "品質の指定が正しくありません")
    created, skipped = [], []
    for f in files:
        name = Path(f.filename or "audio").name
        ext = Path(name).suffix.lower()
        if ext not in SUPPORTED_EXT:
            skipped.append({"file": name, "reason": "対応していない形式です"})
            continue
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            shutil.copyfileobj(f.file, tmp)
            tmp_path = Path(tmp.name)
        try:
            title, artist = _guess_title(Path(name).stem)
            meta = library.new_track(tmp_path, title=title, artist=artist)
        finally:
            tmp_path.unlink(missing_ok=True)
        separation.submit(meta["id"], {"mode": mode, "quality": quality, "device": device})
        created.append(meta["id"])
    return {"created": created, "skipped": skipped}


def _guess_title(stem: str) -> tuple[str, str]:
    """「アーティスト - 曲名」形式のファイル名を分解する。"""
    for sep in (" - ", " – ", "－", "-"):
        if sep in stem:
            a, t = stem.split(sep, 1)
            if a.strip() and t.strip():
                return t.strip(), a.strip()
    return stem.strip(), ""


class TrackPatch(BaseModel):
    title: str | None = None
    artist: str | None = None
    lyric_offset: float | None = None
    lyric_fs: int | None = None
    lyric_color: str | None = None


@app.patch("/api/tracks/{track_id}")
def patch_track(track_id: str, body: TrackPatch) -> dict:
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    return library.update_meta(track_id, **patch)


@app.get("/api/tracks/{track_id}/cover")
def get_cover(track_id: str):
    try:
        p = library.cover_path(track_id)
    except ValueError:
        raise HTTPException(404)
    if not p:
        raise HTTPException(404, "ジャケット画像がありません")
    return FileResponse(p, headers={"Cache-Control": "max-age=86400"})


@app.get("/api/tracks/{track_id}/stems/{stem}")
def stem(track_id: str, stem: str) -> FileResponse:
    try:
        p = library.stem_path(track_id, stem)
    except ValueError:
        raise HTTPException(404)
    if not p.exists():
        raise HTTPException(404, "このトラックはまだありません")
    return FileResponse(p, media_type="audio/wav")


@app.post("/api/tracks/{track_id}/analyze")
def analyze(track_id: str) -> dict:
    from .analysis import analyze_file

    p = library.stem_path(track_id, "inst")
    if not p.exists():
        p = library.source_path(track_id)
    if p is None or not p.exists():
        raise HTTPException(404, "音源がありません")
    res = analyze_file(str(p))
    return library.update_meta(track_id, key=res.to_dict())


# ---------- 歌詞・翻訳 ----------
class LyricsBody(BaseModel):
    lrc: str


class TranslationBody(BaseModel):
    lang: str
    text: str | None = None  # 手入力の場合


def _lyrics_payload(track_id: str, lang: str) -> dict:
    p = library.lyrics_path(track_id)
    if not p.exists():
        return {"lines": [], "meta": {}, "offset": 0, "lang": lang, "has_lyrics": False}
    ly = lrc.parse_lrc(p.read_text(encoding="utf-8"))
    cached = library.translation_cache(track_id).get(lang)
    if cached:
        for line in ly.lines:
            line.translation = ""
        lrc.attach_translation(ly, cached)
    data = ly.to_dict()
    data.update(lang=lang, has_lyrics=True, translated=bool(cached))
    return data


@app.get("/api/tracks/{track_id}/lyrics")
def get_lyrics(track_id: str, lang: str = "ja") -> dict:
    return _lyrics_payload(track_id, lang)


@app.put("/api/tracks/{track_id}/lyrics")
def put_lyrics(track_id: str, body: LyricsBody) -> dict:
    parsed = lrc.parse_lrc(body.lrc)
    if not parsed.lines:
        raise HTTPException(400, "LRC 形式の歌詞が見つかりません。[00:12.34]歌詞 の形式で貼り付けてください")
    library.lyrics_path(track_id).write_text(body.lrc, encoding="utf-8")
    library.update_meta(track_id, has_lyrics=True)
    return _lyrics_payload(track_id, load_settings().get("language", "ja"))


@app.post("/api/tracks/{track_id}/translation")
def make_translation(track_id: str, body: TranslationBody) -> dict:
    p = library.lyrics_path(track_id)
    if not p.exists():
        raise HTTPException(400, "先に歌詞を追加してください")
    ly = lrc.parse_lrc(p.read_text(encoding="utf-8"))
    source_lines = [l.text for l in ly.lines if l.text]
    if body.text is not None:
        lines = lrc.plain_to_lines(body.text)
    else:
        s = load_settings()
        key = translate.api_key(s)
        if not key:
            raise HTTPException(400, "翻訳には API キーが必要です。設定画面で入力するか、訳詞を貼り付けてください")
        try:
            lines = translate.translate_lines(source_lines, body.lang, key, s.get("translation_model"))
        except translate.TranslationError as e:
            raise HTTPException(502, str(e))
    library.save_translation(track_id, body.lang, lines)
    return _lyrics_payload(track_id, body.lang)


# ---------- 配信オーバーレイ用 WebSocket ----------
class Hub:
    """再生画面 → サーバー → オーバーレイ へ、歌詞の状態を中継する。"""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.last_state: dict | None = None
        self.last_lyrics: dict | None = None

    async def join(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)
        await ws.send_text(json.dumps({"type": "settings", "live": load_settings().get("live", {})}, ensure_ascii=False))
        if self.last_lyrics:
            await ws.send_text(json.dumps(self.last_lyrics, ensure_ascii=False))
        if self.last_state:
            await ws.send_text(json.dumps(self.last_state, ensure_ascii=False))

    def leave(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, msg: dict, exclude: WebSocket | None = None) -> None:
        if msg.get("type") == "state":
            self.last_state = msg
        elif msg.get("type") == "lyrics":
            self.last_lyrics = msg
        text = json.dumps(msg, ensure_ascii=False)
        dead = []
        for c in list(self.clients):
            if c is exclude:
                continue
            try:
                await c.send_text(text)
            except Exception:
                dead.append(c)
        for c in dead:
            self.leave(c)


hub = Hub()


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket) -> None:
    await hub.join(ws)
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") in ("state", "lyrics", "preview"):
                await hub.broadcast(msg, exclude=ws)
    except (WebSocketDisconnect, json.JSONDecodeError, RuntimeError):
        hub.leave(ws)


@app.exception_handler(ValueError)
async def value_error(_, exc: ValueError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=400)
