"""Hamoru Beat のローカルサーバー（FastAPI）。

http://127.0.0.1:17890/        アプリ本体
http://127.0.0.1:17890/live    配信用の歌詞オーバーレイ（OBS のブラウザソースに貼る）
"""

from __future__ import annotations

import asyncio
import json
import logging
import platform
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, align, background, board, extras, extras_api, plays, pitch, player, recorder, remote, stage, relay, autofill, config, furigana, importer, jukebox, library, playlists, lyrics as lrc, match, separation, translate, updater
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
    if path in ("/", "/classic", "/live", "/desk") or path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.on_event("startup")
def _startup() -> None:
    separation.recover()  # 前回の途中で止まった曲を片づける（DEVLOG #90）
    threading.Thread(target=recorder.recover, daemon=True).start()  # 録音中に終わった分を仕上げる（v2.4）
    if load_settings()["remote"]["on"]:  # スマホのリモコン（v2.5）
        threading.Thread(target=remote.remote.start, daemon=True).start()
    jukebox.box.watch()  # 曲が終わったら次へ（v2.1・DEVLOG #94）


@app.on_event("startup")
async def _start_relay() -> None:
    loop = asyncio.get_running_loop()
    background.notify = lambda d: asyncio.run_coroutine_threadsafe(hub.broadcast({"type": "desk", "desk": d}), loop)
    feeder.track = None
    app.state.relay = asyncio.create_task(feeder.run())  # 画面を隠している間の歌詞（v2.2・DEVLOG #95）


def _quiet(fn) -> None:  # noqa: ANN001
    try:
        fn()
    except Exception:  # noqa: BLE001
        logging.getLogger("hamoru").exception("終了の片づけ")


@app.on_event("shutdown")
def _shutdown() -> None:
    _quiet(remote.remote.stop)
    if recorder.rec.state == "rec":  # 録音中に閉じても、そこまでを残す（v2.4）
        _quiet(recorder.rec.stop)
    jukebox.box.flush()  # 直前に動かした音量を書き出す（v2.1）
    _quiet(plays.flush)
    separation.stop_worker()  # 常駐している分離ワーカーを止めて GPU メモリを返す（v1.1）
    player.engine.close()  # v1.6：排他で使っていた出力先を返す


# ---------- ページ ----------
@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/classic")
def classic() -> FileResponse:
    """v1.6 までの画面（v2.0 の画面で困ったときの控え）。"""
    return FileResponse(WEB_DIR / "classic.html")


@app.get("/live")
def live_page() -> FileResponse:
    return FileResponse(WEB_DIR / "live.html")


@app.get("/desk")
def desk_page() -> FileResponse:
    return FileResponse(WEB_DIR / "desk.html")


# ---------- v2.2：裏で動かす（窓・ショートカット・デスクトップ歌詞・DEVLOG #95） ----------
class CloseMode(BaseModel):
    close: str


class ActBody(BaseModel):
    action: str


def _need_host():  # noqa: ANN202
    if background.host is None:
        raise HTTPException(409, "アプリ画面で開いているときだけ使えます")
    return background.host


@app.get("/api/background")
def get_background() -> dict:
    s = load_settings()
    h = background.host
    return {"app": h is not None, "live": bool(h and h.live), "close": s["close"], "shortcuts": s["shortcuts"],
            "state": background.hotkeys.state, "desk": s["desk"], "silent": jukebox.box.silent}


@app.post("/api/background/close")
def set_close(body: CloseMode) -> dict:
    if body.close not in ("quit", "tray", "ask"):
        raise HTTPException(400, "閉じ方が正しくありません")
    return {"close": save_settings({"close": body.close})["close"]}


@app.post("/api/background/act")
def background_act(body: ActBody) -> dict:
    if body.action not in background.ACTIONS:
        raise HTTPException(400, "unknown action")
    if body.action == "window":
        _need_host()
    _box(background.act, body.action)
    return get_background()


@app.post("/api/background/show")
def show_app() -> dict:
    _need_host().show_window()
    return {"ok": True}


@app.post("/api/shortcuts")
def set_shortcuts(patch: dict[str, Any]) -> dict:
    """送られた分だけ替えて、登録し直す（空の {} なら「もう一度調べる」）。"""
    s = save_settings({"shortcuts": background.check(patch)})["shortcuts"]
    if background.host:
        background.hotkeys.apply(s)
    return get_background()


class OnBody(BaseModel):
    on: bool


@app.post("/api/live/window")
def live_window(body: OnBody) -> dict:
    """配信ソフトの「ウィンドウキャプチャ」用に、/live だけの窓を開く（v2.3）。"""
    h = _need_host()
    h.open_live() if body.on else h.close_live()
    return {"on": h.live is not None}


@app.delete("/api/shortcuts")
def reset_shortcuts() -> dict:
    d = config.DEFAULT_SETTINGS["shortcuts"]
    return set_shortcuts({"app": d["app"], "global": d["global"]})


@app.post("/api/desk")
async def set_desk(patch: dict[str, Any]) -> dict:
    return await asyncio.to_thread(background.set_desk, patch)


# ---------- v1.6：Python 側の再生（高音質・出力先を選べる・DEVLOG #80） ----------
class PlayerLoad(BaseModel):
    track_id: str
    levels: dict[str, float] | None = None  # 送らなければ、覚えている音量・ミュートのまま（v2.1）
    muted: dict[str, bool] | None = None
    context: list[str] | None = None  # いま流している並び（曲庫の表示順・歌単など）


class PlayerCmd(BaseModel):
    action: str  # play / pause / seek / stem / master / rate / loop / silent / unload
    time: float | None = None
    stem: str | None = None
    level: float | None = None
    muted: bool | None = None
    value: float | None = None


def _player_want() -> None:
    jukebox.box._want()


def _box(fn, *args, **kw):  # noqa: ANN001, ANN202
    try:
        return fn(*args, **kw)
    except jukebox.NoTrack as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/player")
def player_state() -> dict:
    return {**player.engine.status(), "prefs": jukebox.box.prefs(), "silent": jukebox.box.silent,
            "queue": [q["track_id"] for q in list(jukebox.box.queue)]}  # prefs：キーやトレイで変えた音量を画面に合わせる（v2.2）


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
    if body.levels or body.muted:
        _box(jukebox.box.set_prefs, {"levels": body.levels, "muted": body.muted}, apply=False)
    _box(jukebox.box.start, body.track_id, body.context, play=False)
    return {**player.engine.status(), "playback": jukebox.box.prefs()}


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
        _box(jukebox.box.set_prefs, {"levels": {body.stem: body.level} if body.level is not None else {},
                                     "muted": {body.stem: body.muted} if body.muted is not None else {}})
    elif body.action == "master" and body.value is not None:
        _box(jukebox.box.set_prefs, {"master": body.value})
    elif body.action == "rate" and body.value is not None:
        return e.set_rate(body.value)
    elif body.action == "loop":  # time = A、value = B。なければやめる
        return _box(e.set_loop, body.time, body.value)
    elif body.action == "silent":
        jukebox.box.set_silent(bool(body.muted))
    elif body.action == "unload":
        e.unload()
    else:
        raise HTTPException(400, "unknown action")
    return e.status()


# ---------- v2.1：続けて歌う（前の曲・次の曲・次に歌う列・音量の記憶・DEVLOG #94） ----------
class Playback(BaseModel):
    end: str | None = None
    master: float | None = None
    levels: dict[str, float] | None = None
    muted: dict[str, bool] | None = None


class QueueAdd(BaseModel):
    track_ids: list[str]
    first: bool = False


class QueueOrder(BaseModel):
    qids: list[str]


def _need_audio() -> None:
    if not player.available():
        raise HTTPException(503, "sounddevice が入っていません")


@app.post("/api/player/next")
def player_next() -> dict:
    _need_audio()
    _box(jukebox.box.next)
    return player.engine.status()


@app.post("/api/player/prev")
def player_prev() -> dict:
    _need_audio()
    _box(jukebox.box.prev)
    return player.engine.status()


@app.get("/api/playback")
def get_playback() -> dict:
    return jukebox.box.prefs()


@app.post("/api/playback")
def set_playback(body: Playback) -> dict:
    return _box(jukebox.box.set_prefs, body.model_dump(exclude_none=True))


@app.get("/api/queue")
def get_queue() -> dict:
    return jukebox.box.state()


@app.post("/api/queue")
def add_queue(body: QueueAdd) -> dict:
    return _box(jukebox.box.add, body.track_ids, body.first)


@app.patch("/api/queue")
def order_queue(body: QueueOrder) -> dict:
    return jukebox.box.reorder(body.qids)


@app.put("/api/queue")
def replace_queue(body: QueueAdd) -> dict:
    return _box(jukebox.box.replace, body.track_ids)


@app.delete("/api/queue")
def clear_queue() -> dict:
    return jukebox.box.remove()


@app.delete("/api/queue/{qid}")
def remove_queue(qid: str) -> dict:
    return jukebox.box.remove(qid)


@app.get("/api/audio/devices")
def audio_devices(refresh: bool = False) -> dict:
    return {"available": player.available(), "devices": player.list_devices(refresh),
            "audio": load_settings().get("audio") or {}, "status": player.engine.status()["output"],
            "error": player.engine.error}


class AudioOut(BaseModel):
    device: str = ""
    exclusive: bool = False
    pair: int = 0


@app.post("/api/audio/output")
def audio_output(body: AudioOut) -> dict:
    save_settings({"audio": {"device": body.device, "exclusive": body.exclusive, "pair": max(0, body.pair)}})
    st = player.engine.configure(body.device, body.exclusive, max(0, body.pair))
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
    # 確かめる必要がある設定は、それぞれの窓口からだけ変える（v2.2）
    patch = {k: v for k, v in patch.items() if k not in ("close", "shortcuts", "desk", "record", "remote")}
    if isinstance(patch.get("live"), dict):
        patch["live"] = stage.check_live(patch["live"])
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
    jukebox.box.forget(track_id)
    plays.forget(track_id)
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
    export: str = Form(""),  # 書き出すフォルダ（v2.0）
    keep: bool = Form(True),  # 曲庫に入れるか。入れないなら、書き出したあとで消す
    level: bool = Form(False),  # トラックの大きさをそろえる
    playlist: str = Form(""),
) -> dict:
    if mode not in ("harmony", "inst", "three"):
        raise HTTPException(400, "分離モードが正しくありません")
    if quality not in MODEL_PRESETS:
        raise HTTPException(400, "品質の指定が正しくありません")
    if export:
        export = str(extras.folder_ok(export))
    elif not keep:
        raise HTTPException(400, "書き出すフォルダを選んでください")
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
        if playlist and keep:
            _pl_call(playlists.edit_tracks, playlist, [meta["id"]], [])
        separation.submit(meta["id"], {"mode": mode, "quality": quality, "device": device, "export": export, "keep": keep, "level": level})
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
    album: str | None = None
    lyric_offset: float | None = None
    key_shift: int | None = Field(None, ge=-12, le=12)  # 半音（#120）
    lyric_fs: int | None = None
    lyric_color: str | None = None
    match_seen: bool | None = None


@app.patch("/api/tracks/{track_id}")
def patch_track(track_id: str, body: TrackPatch) -> dict:
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    meta = library.update_meta(track_id, **patch)
    if "key_shift" in patch and player.engine.track_id == track_id and not jukebox.box.hold:
        player.engine.set_key(patch["key_shift"])
    return meta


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
    # インストーラーがファイルを上書きできるよう、返事をしてから少しあとにアプリを閉じる（トレイに残さず、必ず終わる）

    def leave() -> None:
        try:
            if background.host:
                _th.Thread(target=background.host.remove_tray, daemon=True).start()
            _th.Event().wait(0.3)
        finally:
            os._exit(0)

    _th.Timer(1.5, leave).start()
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
        s = load_settings()
        await ws.send_text(json.dumps({"type": "settings", "live": s.get("live", {}), "desk": s["desk"]}, ensure_ascii=False))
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


def _relay_lyrics(track_id: str) -> dict:
    meta = library.read_meta(track_id)
    ly = _lyrics_payload(track_id, load_settings()["language"])
    return {"track_id": track_id, "title": meta.get("title", ""), "artist": meta.get("artist", ""), "lines": ly["lines"],
            "offset": ly["offset"], "user_offset": float(meta.get("lyric_offset") or 0)}


feeder = relay.Relay(hub, player.engine, _relay_lyrics)


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket) -> None:
    await hub.join(ws)
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") in ("state", "lyrics", "preview") and feeder.from_ui(msg):
                await hub.broadcast(msg, exclude=ws)
    except (WebSocketDisconnect, json.JSONDecodeError, RuntimeError):
        hub.leave(ws)


# ---------- v2.3：配信（背景画像・読み取り口・区間ごとのハモリ・主播の歌単・DEVLOG #96） ----------
async def _live_changed() -> dict:
    p = stage.image("live_bg")
    s = save_settings({"live": {"bg_rev": p.stat().st_mtime_ns // 1_000_000 if p else 0, **({} if p else {"bg": "none"})}})
    await hub.broadcast({"type": "settings", "live": s["live"]})
    return s["live"]


@app.get("/api/live/background")
def live_background() -> FileResponse:
    p = stage.image("live_bg")
    if not p:
        raise HTTPException(404, "背景画像がありません")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@app.post("/api/live/background")
async def set_live_background(file: UploadFile = File(...)) -> dict:
    stage.save_image("live_bg", await file.read(match.MAX_COVER_BYTES + 1))
    save_settings({"live": {"bg": "image"}})
    return await _live_changed()


@app.delete("/api/live/background")
async def drop_live_background() -> dict:
    stage.drop_image("live_bg")
    return await _live_changed()


class _NowCache:
    key: tuple | None = None
    ly: dict | None = None


def _now() -> dict:
    st = player.engine.status()
    tid = st["track_id"]
    if not tid:
        return stage.now(st, None)
    try:  # 歌詞や曲名を直したら読み直す
        d = library.track_dir(tid)
        key = (tid, load_settings()["language"], *(p.stat().st_mtime_ns if p.exists() else 0
                                                 for p in (d / "meta.json", d / "lyrics.lrc", d / "translation.json")))
        if key != _NowCache.key:
            _NowCache.key, _NowCache.ly = key, _relay_lyrics(tid)
    except (OSError, ValueError):
        return stage.now(st, None)
    return stage.now(st, _NowCache.ly)


@app.get("/api/now")
def now_json() -> dict:
    return _now()


@app.get("/api/now.txt", response_class=PlainTextResponse)
def now_text() -> str:
    return _now()["text"]


@app.get("/api/now/stream")
async def now_stream() -> StreamingResponse:
    """行・曲・再生の状態が変わるたびに 1 件（Server-Sent Events）。"""

    async def gen():  # noqa: ANN202
        last, beat = None, 0
        while True:
            n = await asyncio.to_thread(_now)
            key = (n["title"], n["artist"], n["line"], n["text"], n["translation"], n["playing"])
            beat += 1
            if key != last:
                last, beat = key, 0
                yield f"data: {json.dumps(n, ensure_ascii=False)}\n\n"
            elif beat >= 100:  # 15 秒ごと。相手がいなくなったことに気づけるように
                beat = 0
                yield ": \n\n"
            await asyncio.sleep(0.15)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


class Sections(BaseModel):
    sections: list[dict[str, Any]]


@app.get("/api/tracks/{track_id}/sections")
def get_sections(track_id: str, suggest: bool = False) -> dict:
    _track_exists(track_id)
    if suggest:
        m = library.read_meta(track_id)
        ly = _lyrics_payload(track_id, "ja")
        shift = ly["offset"] + float(m.get("lyric_offset") or 0)  # 歌詞の時間 → 音の時間
        lines = [{**x, "time": max(0.0, x["time"] - shift)} for x in ly["lines"]]
        return {"sections": stage.suggest_sections(lines, float(m.get("duration") or 600))}
    return {"sections": stage.sections_of(track_id)}


@app.put("/api/tracks/{track_id}/sections")
def put_sections(track_id: str, body: Sections) -> dict:
    _track_exists(track_id)
    try:
        s = stage.check_sections(body.sections, library.read_meta(track_id).get("duration"))
    except (KeyError, TypeError):
        raise HTTPException(400, "区間の時間が正しくありません")
    library.update_meta(track_id, harmony_sections=s)
    if player.engine.track_id == track_id:
        player.engine.set_sections(s)
    return {"sections": s}


class BoardName(BaseModel):
    name: str | None = None
    look: dict[str, Any] | None = None  # 右側のパネル（#123）


class BoardItems(BaseModel):
    track_ids: list[str]
    tags: list[str] | None = None
    note: str | None = None
    learn: bool | None = None
    rec: bool | None = None
    hide: bool | None = None
    title: str | None = None  # 手で足した曲だけ（#120）
    artist: str | None = None
    album: str | None = None


class BoardManual(BaseModel):
    title: str
    artist: str = ""
    tags: list[str] = []


class BoardOrder(BaseModel):
    track_ids: list[str] | None = None


class BoardTag(BaseModel):
    old: str
    new: str = ""


@app.get("/api/board")
def get_board() -> dict:
    return board.view()


@app.patch("/api/board")
def name_board(body: BoardName) -> dict:
    if body.name is not None:
        board.rename(body.name)
    if body.look is not None:
        board.set_look(body.look)
    return board.view()


@app.post("/api/board/items")
def board_add(body: BoardItems) -> dict:
    return {"added": board.add(body.track_ids, body.tags), **board.view()}


@app.post("/api/board/manual")
def board_manual(body: BoardManual) -> dict:
    return {"track_id": _box(board.add_manual, body.title, body.artist, body.tags), **board.view()}


class BoardSong(BaseModel):
    title: str
    artist: str = ""


class BoardMany(BaseModel):
    songs: list[BoardSong] = Field(max_length=1000)
    tags: list[str] = []


@app.post("/api/board/manual/many")
def board_manual_many(body: BoardMany) -> dict:
    board.add_manual_many([(s.title, s.artist) for s in body.songs], body.tags)
    return board.view()


@app.patch("/api/board/items")
def board_edit(body: BoardItems) -> dict:
    board.edit(body.track_ids, body.model_dump(exclude={"track_ids"}))
    return board.view()


@app.post("/api/board/remove")
def board_remove(body: BoardOrder) -> dict:
    board.remove(body.track_ids or [])
    return board.view()


@app.post("/api/board/order")
def board_order(body: BoardOrder) -> dict:
    board.order(body.track_ids)
    return board.view()


@app.post("/api/board/tags")
def board_tag(body: BoardTag) -> dict:
    board.rename_tag(body.old, body.new)
    return board.view()


@app.get("/api/board/draw")
def board_draw(tag: str = "", learn: bool = False) -> dict:
    pick = board.draw(tag, learn)
    if not pick:
        raise HTTPException(404, "選べる曲がありません")
    return pick


@app.get("/api/board/avatar")
def board_avatar() -> FileResponse:
    p = board.avatar_path()
    if not p:
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@app.post("/api/board/avatar")
async def set_board_avatar(file: UploadFile = File(...)) -> dict:
    stage.save_image("board_avatar", await file.read(match.MAX_COVER_BYTES + 1))
    return board.view()


def _board_kind(kind: str) -> str:
    if kind not in board.IMAGES:
        raise HTTPException(404)
    return f"board_{kind}"


@app.get("/api/board/image/{kind}")
def board_image(kind: str) -> FileResponse:
    p = stage.image(_board_kind(kind))
    if not p:
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@app.post("/api/board/image/{kind}")
async def set_board_image(kind: str, file: UploadFile = File(...)) -> dict:
    stem = _board_kind(kind)
    data = await file.read(board.MAX_VIDEO + 1)
    if kind == "bg" and board.video_ext(data):
        _box(board.save_video, data)
    else:
        _box(stage.save_image, stem, data)
    return board.view()


@app.delete("/api/board/image/{kind}")
def drop_board_image(kind: str) -> dict:
    stage.drop_image(_board_kind(kind))
    if kind == "bg":
        board.set_look({"scene": "sky"})
    return board.view()


@app.get("/api/board/covers")
def board_covers() -> dict:
    return board.filler.state


@app.post("/api/board/covers")
def board_fill_covers() -> dict:
    return board.filler.start([i["track_id"] for i in board.view()["items"] if not i["has_cover"] and not i["manual"]])


@app.delete("/api/board/covers")
def board_stop_covers() -> dict:
    board.filler.stop()
    return board.filler.state


# ---------- v2.4：録音と音の高さ（DEVLOG #97） ----------
class RecStart(BaseModel):
    track_id: str
    begin: float = 0
    end: float | None = None


class TakeIds(BaseModel):
    ids: list[str]


class TakeExport(BaseModel):
    formats: list[str]
    dest: str = ""  # 空なら録音のフォルダ（v2.0）
    safe: bool = True


@app.get("/api/record")
def record_status() -> dict:
    return recorder.rec.status()


@app.get("/api/record/inputs")
def record_inputs(refresh: bool = False) -> dict:
    if refresh and recorder.rec.state == "idle":
        player.list_devices(True)
    return {"available": player.available(), "inputs": recorder.list_inputs(), "prefs": recorder.rec.prefs()}


@app.post("/api/record/prefs")
def record_prefs(patch: dict[str, Any]) -> dict:
    return recorder.rec.set_prefs(patch)


@app.post("/api/record/test")
def record_test(body: OnBody) -> dict:
    _need_audio()
    return recorder.rec.test(body.on)


@app.post("/api/record/calibrate")
def record_calibrate() -> dict:
    _need_audio()
    return recorder.calibrate(recorder.rec)


@app.post("/api/record/start")
def record_start(body: RecStart) -> dict:
    _need_audio()
    _track_exists(body.track_id)
    return _box(recorder.rec.start, body.track_id, body.begin, body.end)


@app.post("/api/record/{action}")
def record_control(action: str) -> dict:
    r = recorder.rec
    acts = {"pause": lambda: r.pause(True), "resume": lambda: r.pause(False), "stop": r.stop, "cancel": r.cancel}
    if action not in acts:
        raise HTTPException(404)
    return acts[action]()


@app.get("/api/tracks/{track_id}/pitch")
def track_pitch(track_id: str) -> dict:
    _track_exists(track_id)
    d = pitch.melody(track_id)
    return {k: d[k] for k in ("hop", "midi", "low", "high")}


@app.get("/api/tracks/{track_id}/voice")
def track_voice(track_id: str) -> dict:
    _track_exists(track_id)
    return {"on": pitch.voice(track_id)}


@app.get("/api/takes")
def get_takes() -> list[dict]:
    return recorder.takes()


@app.post("/api/takes/trash")
def trash_takes(body: TakeIds) -> dict:
    return {"removed": recorder.trash(body.ids)}


@app.post("/api/takes/reveal")
def reveal_takes() -> dict:
    recorder.reveal()
    return {"ok": True}


@app.patch("/api/takes/{take_id}/mix")
def take_mix(take_id: str, patch: dict[str, Any]) -> dict:
    return recorder.set_mix(take_id, patch)


@app.post("/api/takes/{take_id}/preview")
def take_preview(take_id: str) -> dict:
    _need_audio()
    return recorder.preview(take_id)


@app.post("/api/takes/{take_id}/align")
def take_align(take_id: str) -> dict:
    ms = recorder.suggest_align(take_id)
    if ms is None:
        raise HTTPException(409, "歌い出しがはっきりしないため、自動では合わせられません")
    return recorder.set_mix(take_id, {"align_ms": ms})


@app.post("/api/takes/{take_id}/leak")
def take_leak(take_id: str, body: OnBody) -> dict:
    return recorder.remove_leak(take_id, body.on)


@app.post("/api/takes/{take_id}/export")
def take_export(take_id: str, body: TakeExport) -> dict:
    return {"files": recorder.export(take_id, body.formats, body.dest, body.safe)}


@app.post("/api/takes/{take_id}/reveal")
def take_reveal(take_id: str) -> dict:
    recorder.reveal(take_id)
    return {"ok": True}


# ---------- v2.5：スマホのリモコン（この PC の画面から設定する分だけ。スマホ側は remote.py・DEVLOG #98） ----------
class RemoteBody(BaseModel):
    on: bool | None = None
    volume: bool | None = None


@app.get("/api/remote")
def get_remote() -> dict:
    return remote.remote.status()


@app.post("/api/remote")
def set_remote(body: RemoteBody) -> dict:
    save_settings({"remote": body.model_dump(exclude_none=True)})
    if body.on is not None:
        remote.remote.apply(body.on)
    return remote.remote.status()


@app.post("/api/remote/code")
def new_remote_code() -> dict:
    remote.pairing.renew()
    return remote.remote.status()


@app.delete("/api/remote/devices")
def forget_remotes() -> dict:
    remote.forget()
    return remote.remote.status()


@app.delete("/api/remote/devices/{device_id}")
def forget_remote(device_id: str) -> dict:
    remote.forget(device_id)
    return remote.remote.status()


app.include_router(extras_api.router)


@app.exception_handler(ValueError)
async def value_error(_, exc: ValueError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(KeyError)
async def key_error(_, exc: KeyError) -> JSONResponse:
    return JSONResponse({"detail": str(exc).strip("'")}, status_code=404)
