"""Hamoru Beat のローカルサーバー（FastAPI）。

http://127.0.0.1:17890/        アプリ本体
http://127.0.0.1:17890/live    配信用の歌詞オーバーレイ（OBS のブラウザソースに貼る）
"""

from __future__ import annotations

import asyncio
import json
import platform
import shutil
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, align, player, autofill, config, furigana, importer, library, playlists, lyrics as lrc, match, separation, translate, updater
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


@app.on_event("startup")
def _startup() -> None:
    separation.recover()  # 前回の途中で止まった曲を片づける（DEVLOG #90）


@app.on_event("shutdown")
def _shutdown() -> None:
    separation.stop_worker()  # 常駐している分離ワーカーを止めて GPU メモリを返す（v1.1）
    player.engine.close()  # v1.6：排他で使っていた出力先を返す


# ---------- ページ ----------
@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/live")
def live_page() -> FileResponse:
    return FileResponse(WEB_DIR / "live.html")


# ---------- v1.6：Python 側の再生（高音質・出力先を選べる・DEVLOG #80） ----------
class PlayerLoad(BaseModel):
    track_id: str
    levels: dict[str, float] = {}
    muted: dict[str, bool] = {}


class PlayerCmd(BaseModel):
    action: str  # play / pause / seek / stem / master / unload
    time: float | None = None
    stem: str | None = None
    level: float | None = None
    muted: bool | None = None
    value: float | None = None


def _player_want() -> None:
    if not player.engine.stream_open():
        a = load_settings().get("audio") or {}
        player.engine.want = {"device": a.get("device", ""), "exclusive": bool(a.get("exclusive"))}


@app.get("/api/player")
def player_state() -> dict:
    return player.engine.status()


@app.post("/api/player/load")
def player_load(body: PlayerLoad) -> dict:
    if not player.available():
        raise HTTPException(503, "sounddevice が入っていません")
    try:
        meta = library.read_meta(body.track_id)
        paths = {s: library.stem_path(body.track_id, s) for s in meta.get("stems", [])}
    except (ValueError, OSError):
        raise HTTPException(404, "曲が見つかりません")
    paths = {s: p for s, p in paths.items() if p.exists()}
    if not paths:
        raise HTTPException(404, "このトラックはまだありません")
    _player_want()
    return player.engine.load(body.track_id, paths, body.levels, body.muted)


@app.post("/api/player/cmd")
def player_cmd(body: PlayerCmd) -> dict:
    e = player.engine
    if body.action == "play":
        _player_want()
        return e.play()
    if body.action == "pause":
        return e.pause()
    if body.action == "seek" and body.time is not None:
        return e.seek(body.time)
    if body.action == "stem" and body.stem in library.STEM_NAMES:
        e.set_stem(body.stem, body.level, body.muted)
    elif body.action == "master" and body.value is not None:
        e.set_master(body.value)
    elif body.action == "unload":
        e.unload()
    else:
        raise HTTPException(400, "unknown action")
    return e.status()


@app.get("/api/audio/devices")
def audio_devices(refresh: bool = False) -> dict:
    return {"available": player.available(), "devices": player.list_devices(refresh),
            "audio": load_settings().get("audio") or {}, "status": player.engine.status()["output"],
            "error": player.engine.error}


class AudioOut(BaseModel):
    device: str = ""
    exclusive: bool = False


@app.post("/api/audio/output")
def audio_output(body: AudioOut) -> dict:
    save_settings({"audio": {"device": body.device, "exclusive": body.exclusive}})
    st = player.engine.configure(body.device, body.exclusive)
    return {"status": st["output"], "error": player.engine.error}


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
        # v1.3：不具合の報告に添える環境（ユーザー名やファイルの場所は含めない）
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": platform.python_version(),
        # v1.5：インストーラー版か、自分で入れた開発版か
        "installed": config.INSTALLED,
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
    separation.cancel(track_id)  # 分離の途中・順番待ちなら、まず止める
    library.delete_track(track_id)
    playlists.remove_track_everywhere(track_id)
    return {"ok": True}


@app.get("/api/separation")
def separation_state() -> dict:
    return separation.state()


@app.post("/api/separation/{action}")
def separation_control(action: str) -> dict:
    if action not in ("pause", "resume"):
        raise HTTPException(400, "unknown action")
    try:
        return separation.pause() if action == "pause" else separation.resume()
    except (RuntimeError, OSError) as e:
        raise HTTPException(500, str(e))


@app.post("/api/tracks/{track_id}/retry")
def retry_track(track_id: str) -> dict:
    try:
        separation.retry(track_id)
        return library.read_meta(track_id)
    except FileNotFoundError:
        raise HTTPException(404, "曲が見つかりません")
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------- 歌単（v1.3・DEVLOG #64） ----------
class PlaylistBody(BaseModel):
    name: str


class PlaylistTracksBody(BaseModel):
    add: list[str] = []
    remove: list[str] = []


def _pl_call(fn, *a):
    try:
        return fn(*a)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'"))


@app.get("/api/playlists")
def get_playlists() -> list[dict]:
    return playlists.list_all({t["id"] for t in library.list_tracks()})


@app.post("/api/playlists")
def new_playlist(body: PlaylistBody) -> dict:
    return _pl_call(playlists.create, body.name)


@app.patch("/api/playlists/{pid}")
def rename_playlist(pid: str, body: PlaylistBody) -> dict:
    return _pl_call(playlists.rename, pid, body.name)


@app.delete("/api/playlists/{pid}")
def delete_playlist(pid: str) -> dict:
    playlists.delete(pid)
    return {"ok": True}


@app.post("/api/playlists/{pid}/tracks")
def playlist_tracks(pid: str, body: PlaylistTracksBody) -> dict:
    return _pl_call(playlists.edit_tracks, pid, body.add, body.remove)


@app.post("/api/import")
def import_song(
    title: str = Form(""),
    artist: str = Form(""),
    inst: UploadFile = File(...),
    lead: UploadFile | None = File(None),
    backing: UploadFile | None = File(None),
    lyrics: UploadFile | None = File(None),
    cover: UploadFile | None = File(None),
) -> dict:
    """分離済みの 1 曲を取り込む（DEVLOG #91）。"""
    with tempfile.TemporaryDirectory(prefix="hamoru_import_", dir=config.UPLOAD_DIR, ignore_cleanup_errors=True) as tmp:
        stems: dict[str, Path] = {}
        for name, f in (("inst", inst), ("lead", lead), ("backing", backing)):
            if f is None:
                continue
            ext = Path(f.filename or "").suffix.lower()
            if ext not in SUPPORTED_EXT:
                raise HTTPException(400, "対応していない形式です")
            stems[name] = Path(tmp) / f"{name}{ext}"
            with stems[name].open("wb") as out:
                shutil.copyfileobj(f.file, out, 1 << 20)
        try:
            res = importer.import_track(
                stems, title, artist,
                lyric=lyrics.file.read(2 << 20) if lyrics else None,
                cover=cover.file.read(match.MAX_COVER_BYTES + 1) if cover else None,
            )
        except ValueError as e:
            raise HTTPException(400, str(e))
    importer.fill_missing(res["track"]["id"])
    return res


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
    match_seen: bool | None = None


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
# ---------- 歌詞とジャケットの取り込み（v1.3・DEVLOG #48） ----------
def _query(track_id: str, title: str | None, artist: str | None) -> tuple[dict, str, str]:
    try:
        meta = library.read_meta(track_id)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "曲が見つかりません")
    t = (title if title is not None else match.clean_query_title(meta.get("title", ""))).strip()
    a = (artist if artist is not None else meta.get("artist", "")).strip()
    if not t:
        raise HTTPException(400, "曲名を入力してください")
    return meta, t, a


@app.get("/api/tracks/{track_id}/match")
def find_match(track_id: str, title: str | None = None, artist: str | None = None) -> dict:
    meta, t, a = _query(track_id, title, artist)
    try:
        cands = match.find(t, a, meta.get("duration"))
    except Exception as e:
        raise HTTPException(502, f"検索できませんでした（インターネットの接続を確認してください）：{e}")
    return {"title": t, "artist": a, "duration": meta.get("duration"), "candidates": [c.to_dict() for c in cands]}


class ApplyBody(BaseModel):
    id: str
    cover_url: str = ""
    use_lyrics: bool = True
    use_cover: bool = True
    artist: str = ""
    mode: str = "auto"  # auto / synced / align
    duration: float | None = None
    store_url: str = ""
    cover_source: str = ""


@app.post("/api/tracks/{track_id}/match/apply")
def apply_match(track_id: str, body: ApplyBody) -> dict:
    try:
        library.read_meta(track_id)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "曲が見つかりません")
    if body.cover_url and not match.cover_url_allowed(body.cover_url):
        raise HTTPException(400, "このジャケットの URL は使えません")
    try:
        done = autofill.apply_candidate(track_id, body.id, body.cover_url, body.use_lyrics, body.use_cover,
                                        artist=body.artist, mode=body.mode, cand_duration=body.duration,
                                        store_url=body.store_url, cover_source=body.cover_source or "online")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"取り込めませんでした：{e}")
    meta = library.update_meta(track_id, match={**(library.read_meta(track_id).get("match") or {}), "status": "chosen"})
    return {"applied": done, "track": meta}


@app.post("/api/tracks/{track_id}/cover")
async def upload_cover(track_id: str, file: UploadFile = File(...)) -> dict:
    try:
        library.read_meta(track_id)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "曲が見つかりません")
    data = await file.read(match.MAX_COVER_BYTES + 1)
    if len(data) > match.MAX_COVER_BYTES:
        raise HTTPException(400, "画像が大きすぎます（8MB まで）")
    ext = match.image_ext(data)
    if not ext:
        raise HTTPException(400, "JPG・PNG・WebP の画像を選んでください")
    return library.set_cover(track_id, data, ext, source="user")


@app.delete("/api/tracks/{track_id}/cover")
def remove_cover(track_id: str) -> dict:
    try:
        library.read_meta(track_id)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "曲が見つかりません")
    return library.reset_cover(track_id)


class AlignBody(BaseModel):
    text: str | None = None  # 省略すると保存済みの時間なし歌詞を使う


@app.post("/api/tracks/{track_id}/align")
def start_align(track_id: str, body: AlignBody) -> dict:
    try:
        library.read_meta(track_id)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "曲が見つかりません")
    text = body.text
    if text is None:
        p = library.track_dir(track_id) / "lyrics_plain.txt"
        text = p.read_text(encoding="utf-8") if p.exists() else ""
    try:
        return align.start(track_id, text)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.get("/api/align/status")
def align_status() -> dict:
    return {"available": align.available()}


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


# ---------- 新しい版のお知らせと一括更新（v1.5・DEVLOG #74） ----------
@app.get("/api/update")
def update_check(force: bool = False) -> dict:
    s = load_settings()
    if not s.get("update_check", True) and not force:
        return {"disabled": True, "current": __version__}
    info = updater.check(force=force)
    info["skipped"] = bool(info["newer"] and info["latest"] == s.get("skip_version"))
    return info


@app.post("/api/update/download")
def update_download() -> dict:
    try:
        return updater.start_download()
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.get("/api/update/status")
def update_status() -> dict:
    return updater.status()


@app.post("/api/update/install")
def update_install() -> dict:
    try:
        updater.install_and_quit()
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    import os
    import threading as _th
    # インストーラーがファイルを上書きできるよう、返事をしてから少しあとにアプリを閉じる
    _th.Timer(1.5, lambda: os._exit(0)).start()
    return {"ok": True}


# ---------- 画面のエラーの記録（DEVLOG #70） ----------
class ClientLog(BaseModel):
    msg: str = ""
    page: str = ""


@app.post("/api/client-log")
def client_log(body: ClientLog) -> dict:
    from datetime import datetime
    from .config import LOG_DIR
    p = LOG_DIR / "client.log"
    try:
        if p.exists() and p.stat().st_size > 512_000:
            p.write_text("", encoding="utf-8")
        with p.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {body.page[:80]} {body.msg[:2000]}\n")
    except OSError:
        pass
    return {"ok": True}


# ---------- ふりがな（v1.4・DEVLOG #68） ----------
FURIGANA_MISSING = "ふりがなの部品が入っていません。" + config.FURIGANA_HINT


class FuriganaBody(BaseModel):
    lines: list[str] = []
    words: bool = False


class FuriganaWords(BaseModel):
    overrides: dict[str, str] = {}


def _track_exists(track_id: str) -> None:
    try:
        library.read_meta(track_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "曲が見つかりません")


@app.post("/api/tracks/{track_id}/furigana")
def furigana_lines(track_id: str, body: FuriganaBody) -> dict:
    _track_exists(track_id)
    if not furigana.available():
        raise HTTPException(409, FURIGANA_MISSING)
    ov = furigana.load_overrides(track_id)
    lines = [str(x)[:500] for x in body.lines[:400]]
    out = {"lines": [furigana.ruby(x, ov) for x in lines]}
    if body.words:
        out["words"] = furigana.words(lines, ov)
    return out


@app.put("/api/tracks/{track_id}/furigana")
def furigana_save(track_id: str, body: FuriganaWords) -> dict:
    _track_exists(track_id)
    return {"overrides": furigana.save_overrides(track_id, body.overrides)}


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
