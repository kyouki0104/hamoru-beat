"""extras.py の窓口（v2.0・DEVLOG #114）。server.py が取り込む。"""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import background, config, dml, extras, furigana, importer, library, playlists, plays, qr, separation, stage

router = APIRouter()


def _track(track_id: str) -> dict:
    try:
        return library.read_meta(track_id)
    except (OSError, ValueError):
        raise HTTPException(404, "曲が見つかりません")


@router.get("/api/ui")
def get_ui() -> dict:
    return extras.ui()


@router.patch("/api/ui")
def patch_ui(patch: dict[str, Any]) -> dict:
    extras.save_ui(patch)
    return {"ok": True}


BG_MAGIC = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp", b"BM": ".bmp"}


@router.get("/api/ui/bg")
def get_bg():  # noqa: ANN201
    from fastapi.responses import FileResponse

    p = stage.image("ui_bg")
    if not p:
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@router.post("/api/ui/bg")
async def set_bg(file: UploadFile = File(...)) -> dict:
    """画面の背景（v2.0）。20 MB まで。"""
    data = await file.read(20 * 1048576 + 1)
    ext = next((e for m, e in BG_MAGIC.items() if data.startswith(m)), None)
    if not ext or len(data) > 20 * 1048576:
        raise HTTPException(400, "JPG・PNG・WebP・BMP の画像（20 MB まで）を選んでください")
    stage.drop_image("ui_bg")
    (config.DATA_DIR / f"ui_bg{ext}").write_bytes(data)
    return {"ok": True}


@router.get("/api/plays")
def get_plays() -> dict:
    return plays.view()


class Pick(BaseModel):
    start: str = ""


@router.post("/api/pick/folder")
def pick_folder(body: Pick) -> dict:
    if background.host is None:
        raise HTTPException(409, "アプリ画面で開いているときだけ使えます")
    return {"path": background.host.pick_folder(body.start)}


SAVE_TYPES = {".html": "HTML", ".png": "PNG", ".webm": "WebM"}


@router.post("/api/save")
async def save_as(file: UploadFile = File(...)) -> dict:
    """歌単の共有ページや画像を、選んだ場所に保存する。窓の中ではブラウザのダウンロードが使えないため（#120）。"""
    if background.host is None:
        raise HTTPException(409, "アプリ画面で開いているときだけ使えます")
    name = Path(file.filename or "").name
    ext = Path(name).suffix.lower()
    if ext not in SAVE_TYPES:
        raise HTTPException(400, "保存できない種類のファイルです")
    data = await file.read()
    path = await run_in_threadpool(background.host.pick_save, name, f"{SAVE_TYPES[ext]} (*{ext})")
    if not path:
        return {"path": ""}
    p = Path(path)
    p = p if p.suffix.lower() == ext else p.with_name(p.name + ext)
    try:
        await run_in_threadpool(p.write_bytes, data)
    except OSError as e:
        raise HTTPException(400, f"保存できませんでした：{e.strerror}")
    return {"path": str(p)}


@router.get("/api/qr")
def get_qr(text: str) -> dict:
    """自分で公開したページのアドレスを、共有画像の QR コードにする。外には何も送らない。"""
    if not text.lower().startswith(("https://", "http://")):
        raise HTTPException(400, "https:// で始まるアドレスを入れてください")
    try:
        return {"rows": ["".join("1" if v else "0" for v in r) for r in qr.matrix(text)]}
    except ValueError as e:
        raise HTTPException(400, str(e))


class Place(BaseModel):
    what: str = "path"
    id: str = ""
    path: str = ""


@router.post("/api/folder/check")
def check_folder(body: Place) -> dict:
    return {"path": str(extras.folder_ok(body.path))}


@router.post("/api/reveal")
def reveal(body: Place) -> dict:
    if body.what == "track":
        _track(body.id)
    extras.reveal(body.what, body.id, body.path)
    return {"ok": True}


# ---------- 入れ物 ----------
class Ids(BaseModel):
    ids: list[str]


class Move(BaseModel):
    id: str
    dest: str


@router.get("/api/storage")
def get_storage() -> dict:
    return extras.storage()


@router.post("/api/storage/clean")
def clean_storage(body: Ids) -> dict:
    return {"freed": extras.clean(body.ids)}


@router.get("/api/storage/move")
def move_state() -> dict:
    return {"moving": extras.mover.state, "last": extras.mover.last}


@router.post("/api/storage/move")
def move_storage(body: Move) -> dict:
    extras.mover.start(body.id, body.dest)
    return move_state()


@router.delete("/api/storage/move")
def stop_move() -> dict:
    extras.mover.stop()
    return move_state()


# ---------- AMD の GPU（#125） ----------
@router.get("/api/dml")
def get_dml() -> dict:
    return dml.status()


@router.post("/api/dml")
def install_dml() -> dict:
    return dml.install()


# ---------- モデル ----------
@router.get("/api/models")
def get_models(device: str = "auto") -> list[dict]:
    return extras.model_files(device)


@router.post("/api/models/{mid}")
def get_model(mid: str, device: str = "auto") -> list[dict]:
    extras.download_model(mid, device)
    return extras.model_files(device)


@router.delete("/api/models/{mid}")
def cancel_model(mid: str, device: str = "auto") -> list[dict]:
    extras.cancel_model(mid, device)
    return extras.model_files(device)


@router.post("/api/separation/release/memory")
def release_memory() -> dict:
    if separation.state()["current"]:
        raise HTTPException(409, "分離の途中です")
    separation.stop_worker()
    return {"ok": True}


# ---------- 分けずに取り込む・あとから分ける ----------
@router.post("/api/import/raw")
def import_raw(file: UploadFile = File(...)) -> dict:
    from .server import _guess_title

    name = Path(file.filename or "audio").name
    ext = Path(name).suffix.lower()
    if ext not in config.SUPPORTED_EXT:
        raise HTTPException(400, "対応していない形式です")
    title, artist = _guess_title(Path(name).stem)
    with tempfile.TemporaryDirectory(prefix="hamoru_raw_", dir=config.UPLOAD_DIR, ignore_cleanup_errors=True) as tmp:
        p = Path(tmp) / f"source{ext}"
        with p.open("wb") as out:
            shutil.copyfileobj(file.file, out, 1 << 20)
        t = extras.import_raw(p, title, artist)
    importer.fill_missing(t["id"])
    return t


class Again(BaseModel):
    mode: str = "three"
    quality: str = "medium"
    device: str = "auto"
    level: bool = False


@router.post("/api/tracks/{track_id}/separate")
def separate_again(track_id: str, body: Again) -> dict:
    m = _track(track_id)
    if m.get("status") != "done" or not library.source_path(track_id):
        raise HTTPException(400, "元の音源が見つかりません")
    if body.mode not in ("harmony", "inst", "three") or body.quality not in config.MODEL_PRESETS:
        raise HTTPException(400, "分離モードが正しくありません")
    library.update_meta(track_id, sep_error=None)
    separation.submit(track_id, {**body.model_dump(), "again": True})
    return library.read_meta(track_id)


@router.post("/api/tracks/{track_id}/cancel")
def cancel_again(track_id: str) -> dict:
    """曲庫にある曲の分け直しをやめる。曲は消さない。"""
    m = _track(track_id)
    if not (m.get("options") or {}).get("again"):
        raise HTTPException(400, "分け直しの途中ではありません")
    running = separation.state()["current"] == track_id
    separation.cancel(track_id)
    if not running and m.get("status") == "queued":
        library.update_meta(track_id, status="done", progress=100, step="完了")
    return library.read_meta(track_id)


# ---------- 歌詞 ----------
class OnBody(BaseModel):
    on: bool


@router.post("/api/tracks/{track_id}/calibrate")
def calibrate(track_id: str, body: OnBody) -> dict:
    _track(track_id)
    try:
        return extras.calibrate(track_id, body.on)
    except (RuntimeError, FileNotFoundError) as e:
        raise HTTPException(409, str(e))


@router.get("/api/tracks/{track_id}/furigana")
def get_overrides(track_id: str) -> dict:
    _track(track_id)
    return {"available": furigana.available(), "overrides": furigana.load_overrides(track_id)}


@router.get("/api/batch")
def batch_state() -> dict:
    return extras.batch.state


@router.post("/api/batch/{kind}")
def batch_start(kind: str) -> dict:
    return extras.batch.start(kind)


@router.delete("/api/batch")
def batch_stop() -> dict:
    return extras.batch.stop()


# ---------- 記録・診断・自動起動・古いデータ ----------
class Note(BaseModel):
    note: str = ""


@router.get("/api/logs/{name}")
def logs(name: str) -> dict:
    return {"text": extras.tail(name), "path": str(config.LOG_DIR / extras.LOGS.get(name, ""))}


@router.post("/api/diagnostics")
def diagnostics(body: Note) -> dict:
    p = Path(extras.diagnose(body.note))
    return {"path": str(p), "folder": str(p.parent)}


@router.get("/api/autostart")
def get_autostart() -> dict:
    return {"on": extras.autostart()}


@router.post("/api/autostart")
def set_autostart(body: OnBody) -> dict:
    return {"on": extras.autostart(body.on)}


@router.get("/api/paths")
def paths() -> dict:
    return {"data": str(config.DATA_DIR), "library": str(config.LIBRARY_DIR.resolve()), "env": str(extras._env_dir()),
            "models": str(config.MODELS_DIR.resolve())}


@router.get("/api/oldlib")
def old_library() -> dict:
    p = extras.find_old()
    return extras.old_info(p) if p else {"path": "", "tracks": 0, "new": 0}


@router.post("/api/oldlib/look")
def look_old(body: Place) -> dict:
    return extras.old_info(body.path)


@router.post("/api/oldlib/restore")
def restore_old(body: Place) -> dict:
    return extras.restore_old(body.path)


# ---------- 配信歌詞の自分の書体 ----------
FONT_EXT = {".ttf": b"\x00\x01\x00\x00", ".otf": b"OTTO", ".woff": b"wOFF", ".woff2": b"wOF2"}


@router.post("/api/live/font")
async def set_font(file: UploadFile = File(...)) -> dict:
    data = await file.read(40_000_001)
    ext = Path(file.filename or "").suffix.lower()
    if len(data) > 40_000_000 or not any(data.startswith(m) for m in (*FONT_EXT.values(), b"true", b"ttcf")) or ext not in FONT_EXT:
        raise HTTPException(400, "この書体は読み込めませんでした")
    stage.drop_image("live_font")
    (config.DATA_DIR / f"live_font{ext}").write_bytes(data)
    config.save_settings({"live": {"font_rev": int(time.time())}})  # 開いたままの /live にも読み直させる
    return {"ok": True}


@router.get("/api/live/font")
def get_font():  # noqa: ANN201
    from fastapi.responses import FileResponse

    p = stage.image("live_font")
    if not p:
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


class Cat(BaseModel):
    track_ids: list[str]
    to: str = ""  # 入れる歌単。"" なら外すだけ
    frm: list[str] = []  # 外す歌単


@router.post("/api/playlists/move")
def move_tracks(body: Cat) -> dict:
    """分類を替える（v2.0）。選んだ分類から外して、新しい分類に入れる。ほかの歌単に入っている分は触らない。"""
    for pid in body.frm:
        if pid != body.to:
            playlists.edit_tracks(pid, [], body.track_ids)
    if body.to:
        playlists.edit_tracks(body.to, body.track_ids, [])
    return {"ok": True}
