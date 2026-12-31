"""v2.0 の画面が使う、こまごました機能（DEVLOG #114）：画面の覚え書き、入れ物の大きさと片づけ、置き場所の引っ越し、
分けていない曲の取り込み、まとめて探す・合わせる、モデルのダウンロード、記録と診断、Windows と一緒に起動、古いデータからの復元。
"""

from __future__ import annotations

import io
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

from . import __version__, config, library

log = logging.getLogger("hamoru.extras")
NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}

# ---------- 画面の覚え書き（並び・お気に入り・見た目）。data/ui.json ----------
UI_PATH = config.DATA_DIR / "ui.json"
UI_MAX = 2_000_000
_ui_lock = threading.Lock()


def ui() -> dict[str, Any]:
    try:
        d = json.loads(UI_PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_ui(patch: dict[str, Any]) -> None:
    """いちばん上の項目ごとに入れ替える。None なら消す。"""
    with _ui_lock:
        d = ui()
        for k, v in patch.items():
            if v is None:
                d.pop(k, None)
            else:
                d[str(k)[:40]] = v
        text = json.dumps(d, ensure_ascii=False)
        if len(text) > UI_MAX:
            raise ValueError("覚えておく内容が大きすぎます")
        UI_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = UI_PATH.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(UI_PATH)


# ---------- ファイル名・書き出し ----------
def safe_name(s: str, fallback: str = "未命名") -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", s).strip(". ")[:80].strip(". ")
    return s or fallback


def folder_ok(path: str) -> Path:
    p = Path(str(path).strip().strip('"'))
    if not str(path).strip() or not p.is_absolute():
        raise ValueError("フォルダの場所が正しくありません")
    try:
        p.mkdir(parents=True, exist_ok=True)
        t = p / f".hamoru-{os.getpid()}.tmp"
        t.write_bytes(b"")
        t.unlink()
    except OSError as e:
        raise ValueError("このフォルダには書き込めません") from e
    return p


def level_stems(track_id: str) -> None:
    """全部のトラックに同じ倍率を掛けて、重ねたときの大きさをそろえる（トラックどうしの比は変えない）。"""
    import numpy as np
    import soundfile as sf

    got = {s: sf.read(str(library.stem_path(track_id, s)), dtype="float32", always_2d=True)
           for s in library.STEM_NAMES if library.stem_path(track_id, s).exists()}
    if not got:
        return
    n = max(len(x) for x, _ in got.values())
    mix = np.zeros((n, 2), dtype="float32")
    for x, _ in got.values():
        mix[: len(x)] += x[:, :2] if x.shape[1] >= 2 else x
    top = max(float(np.abs(mix).max()), *(float(np.abs(x).max()) for x, _ in got.values()))
    if top < 1e-4:
        return
    g = min(4.0, 0.89 / top)
    if abs(g - 1) < 0.02:
        return
    for s, (x, sr) in got.items():
        p = library.stem_path(track_id, s)
        tmp = p.with_suffix(".level.wav")
        sf.write(str(tmp), x * g, sr, subtype=sf.info(str(p)).subtype)
        tmp.replace(p)


# 書き出すファイルの名前：メイン・ボーカル・ハモリ・伴奏・ハモリ入りの伴奏（画面の言語に合わせる。画面の lang-dict.js と同じ言葉）
STEM_NAMES = {
    "zh": ("主唱", "人声", "和声", "伴奏", "带和声伴奏"),
    "ja": ("メイン", "ボーカル", "ハモリ", "伴奏", "ハモリ入りの伴奏"),
    "en": ("Lead", "Vocals", "Harmony", "Backing", "Backing with harmony"),
}


def export_stems(track_id: str, dest: str) -> str:
    """「曲名 - アーティスト」のフォルダを作り、全部のトラックを入れる。"""
    m = library.read_meta(track_id)
    mode = (m.get("options") or {}).get("mode")
    name = safe_name(m.get("title", ""))
    d = folder_ok(dest) / safe_name(" - ".join(x for x in (m.get("title"), m.get("artist")) if x))
    d.mkdir(parents=True, exist_ok=True)
    lead, vocal, backing, inst, mixed = STEM_NAMES[config.load_settings()["ui_lang"]]
    labels = {"lead": vocal if mode == "inst" else lead, "backing": backing, "inst": mixed if mode == "harmony" else inst}
    for s in m.get("stems") or []:
        shutil.copy2(library.stem_path(track_id, s), d / f"{name}_{labels[s]}.wav")
    return str(d)


# ---------- 分けずに取り込む ----------
def import_raw(src: Path, title: str, artist: str) -> dict[str, Any]:
    """元の音をそのまま 1 本のトラックとして入れる。あとから分離できるように、元のファイルも残す。"""
    from . import importer

    t = importer.import_track({"inst": src}, title, artist)["track"]
    shutil.copy2(src, library.track_dir(t["id"]) / f"source{src.suffix.lower()}")
    return library.update_meta(t["id"], raw=True, options={"mode": "raw"})


# ---------- 歌詞の時間を合わせ直す・元に戻す ----------
def calibrate(track_id: str, on: bool) -> dict[str, Any]:
    from . import align, lyrics as lrc

    lp = library.lyrics_path(track_id)
    keep = library.track_dir(track_id) / "lyrics_before.lrc"
    if not on:
        if not keep.exists():
            raise ValueError("元の歌詞が残っていません")
        keep.replace(lp)
        return library.update_meta(track_id, calibrated=False, has_lyrics=True)
    if not lp.exists():
        raise ValueError("先に歌詞を追加してください")
    text = lp.read_text(encoding="utf-8")
    parsed = [x for x in lrc.parse_lrc(text).lines if x.text]
    if not align.available() or len(align.clean_lines(text)) < 2:
        align.start(track_id, text)  # 断る理由を同じ言葉で返す
    if not (keep.exists() and library.read_meta(track_id).get("calibrated")):  # 合わせ始める前に残す（すぐ失敗しても比べられるように）
        keep.write_bytes(lp.read_bytes())
    align.start(track_id, "\n".join(x.text for x in parsed),
                trans={x.text.strip(): x.translation for x in parsed if x.translation})  # 部品がない・歌詞が短いときは、ここで断られる
    return library.update_meta(track_id, calibrated=True)


# ---------- まとめて行う仕事 ----------
class Batch:
    def __init__(self) -> None:
        self.state: dict[str, Any] = {"kind": "", "running": False, "done": 0, "total": 0, "ok": 0, "title": ""}
        self._stop = False
        self._lock = threading.Lock()

    def start(self, kind: str) -> dict[str, Any]:
        from . import align

        if kind not in ("match", "align"):
            raise ValueError("unknown task")
        if kind == "align" and not align.available():
            raise ValueError("AI で時間を合わせる部品が入っていません。" + config.AI_PARTS_HINT)
        with self._lock:
            if self.state["running"]:
                raise ValueError("前の仕事が終わっていません")
            ts = [t for t in library.list_tracks() if t.get("status") == "done"]
            if kind == "match":
                ids = [t["id"] for t in ts if not (t.get("has_cover") and t.get("has_lyrics"))]
            else:
                ids = [t["id"] for t in ts if t.get("has_lyrics") and "lead" in (t.get("stems") or [])]
            self._stop = False
            self.state = {"kind": kind, "running": bool(ids), "done": 0, "total": len(ids), "ok": 0, "title": ""}
            if ids:
                threading.Thread(target=self._run, args=(kind, ids), daemon=True, name="hamoru-batch").start()
        return dict(self.state)

    def stop(self) -> dict[str, Any]:
        self._stop = True
        return dict(self.state)

    def _run(self, kind: str, ids: list[str]) -> None:
        try:
            for i in ids:
                if self._stop:
                    break
                try:
                    self.state["title"] = library.read_meta(i).get("title", "")
                    self.state["ok"] += bool(self._match(i) if kind == "match" else self._align(i))
                except Exception:  # noqa: BLE001  1 曲の失敗で全体を止めない
                    log.exception("まとめて %s", kind)
                self.state["done"] += 1
        finally:
            self.state.update(running=False, title="")

    @staticmethod
    def _match(track_id: str) -> bool:
        from .autofill import auto_fill

        a = library.read_meta(track_id)
        auto_fill(track_id)
        b = library.read_meta(track_id)
        return any(bool(b.get(k)) and not a.get(k) for k in ("has_cover", "has_lyrics", "has_plain_lyrics"))

    def _align(self, track_id: str) -> bool:
        calibrate(track_id, True)
        while not self._stop:
            time.sleep(0.5)
            st = (library.read_meta(track_id).get("align") or {}).get("status")
            if st != "running":
                return st != "error"
        return False


batch = Batch()


# ---------- 分離モデル ----------
def model_files(device: str = "auto") -> list[dict[str, Any]]:
    """device が cpu なら、GPU があっても CPU 用のモデルを見る（分離のときと同じ選び方・#124）。"""
    from . import separation

    use = separation.resolve(device)
    table = (config.DML_MODEL_PRESETS if use == "dml" else config.GPU_MODEL_PRESETS if use == "auto" and separation.detect_devices()["cuda"]
             else config.MODEL_PRESETS)
    base, high = table["medium"], table["high"]
    out = [{"id": "vocals", "file": base["vocals"], "need": True}, {"id": "karaoke", "file": base["karaoke"], "need": True}]
    if high["vocals"] != base["vocals"]:
        out.append({"id": "vocals_hq", "file": high["vocals"], "need": False})
    if high["karaoke"] != base["karaoke"]:
        out.append({"id": "karaoke_hq", "file": high["karaoke"], "need": False})
    if table["low"]["vocals"] != base["vocals"]:
        out.append({"id": "vocals_low", "file": table["low"]["vocals"], "need": False})
    for m in out:
        p = config.MODELS_DIR / m["file"]
        m["size"] = p.stat().st_size if p.exists() else 0
        m["ready"] = m["size"] > 1_000_000
        m.update(downloads.get(m["file"], {"state": "", "progress": 0}))
    return out


downloads: dict[str, dict[str, Any]] = {}  # ファイル名 → state（downloading / failed）・progress
_procs: dict[str, subprocess.Popen] = {}
_dl_gate = threading.Lock()  # 同時に 1 つずつ


def download_model(mid: str, device: str = "auto") -> None:
    m = next((x for x in model_files(device) if x["id"] == mid), None)
    if not m:
        raise ValueError("モデルが見つかりません")
    if m["ready"] or m["state"] in ("waiting", "downloading"):
        return
    f = m["file"]
    downloads[f] = {"state": "waiting", "progress": 0}

    def run() -> None:
        with _dl_gate:
            if downloads.get(f, {}).get("state") != "waiting":  # 順番を待つ間に取り消された
                return
            downloads[f] = {"state": "downloading", "progress": 0}
            try:
                p = subprocess.Popen([sys.executable, "-m", "hamoru.separate_worker", "--download", str(config.MODELS_DIR), f],
                                     cwd=str(config.PROJECT_ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **NO_WINDOW)
                _procs[f] = p
                tail = b""
                while chunk := p.stdout.read1(4096):
                    tail = (tail + chunk)[-3000:]
                    hits = re.findall(rb"(\d+)%\|", tail)
                    if hits and f in downloads:
                        downloads[f]["progress"] = int(hits[-1])
                p.wait()
                ok = (config.MODELS_DIR / f).exists() and b"@@done" in tail
                if f in downloads:  # 取り消されていなければ
                    if ok:
                        downloads.pop(f, None)
                    else:
                        log.error("モデルのダウンロード %s: %s", f, tail[-800:].decode("utf-8", "replace"))
                        downloads[f] = {"state": "failed", "progress": 0}
            except OSError:
                log.exception("モデルのダウンロード")
                downloads[f] = {"state": "failed", "progress": 0}
            finally:
                _procs.pop(f, None)

    threading.Thread(target=run, daemon=True, name="hamoru-model").start()


def cancel_model(mid: str, device: str = "auto") -> None:
    f = next((x["file"] for x in model_files(device) if x["id"] == mid), None)
    downloads.pop(f, None)
    p = _procs.get(f)
    if p:
        p.kill()
        p.wait(10)
        # venv の python.exe は中継役で、落としている本体は別のプロセス。書きかけのファイルが消せるまで待つ
        for _ in range(20):
            left = list(config.MODELS_DIR.glob(f"{f}*.partial"))
            for x in left:
                try:
                    x.unlink()
                except OSError:
                    pass
            if not left:
                break
            time.sleep(0.2)


# ---------- 入れ物の大きさ・片づけ・引っ越し ----------
def _size(p: Path) -> int:
    n = 0
    try:
        with os.scandir(p) as it:
            for e in it:
                try:
                    n += _size(Path(e.path)) if e.is_dir(follow_symlinks=False) else e.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
    except OSError:
        pass
    return n


def _env_dir() -> Path:
    return config.PROJECT_ROOT / ("python" if config.INSTALLED else ".venv")


_env_size: int | None = None
MOVABLE = {"library": lambda: config.LIBRARY_DIR, "models": lambda: config.MODELS_DIR}


def _places() -> dict[str, dict[str, Any]]:
    from . import updater

    whisper = config.MODELS_DIR / "whisper"
    return {
        "env": {"dir": _env_dir()},
        "library": {"dir": config.LIBRARY_DIR, "move": True},
        "models": {"dir": config.MODELS_DIR, "move": True, "clean": True, "skip": [whisper]},
        "whisper": {"dir": whisper, "clean": True},
        "tmp": {"dir": config.UPLOAD_DIR, "clean": True},
        "logs": {"dir": config.LOG_DIR, "clean": True},
        "updates": {"dir": updater.DL_DIR, "clean": True},
    }


def storage() -> dict[str, Any]:
    global _env_size
    items = []
    for k, v in _places().items():
        if k == "env":
            if _env_size is None:
                _env_size = _size(v["dir"])
            n = _env_size
        else:
            n = _size(v["dir"].resolve()) - sum(_size(x) for x in v.get("skip", []))
        items.append({"id": k, "size": max(0, n), "path": str(v["dir"].resolve()), "clean": bool(v.get("clean")), "move": bool(v.get("move"))})
    return {"items": items, "moving": mover.state}


def _busy() -> None:
    from . import recorder, separation

    if separation.state()["current"] or separation.queue_size():
        raise ValueError("分離が終わってから行ってください")
    if recorder.rec.state != "idle":
        raise ValueError("録音が終わってから行ってください")
    if _procs:
        raise ValueError("モデルのダウンロードが終わってから行ってください")
    if mover.state:
        raise ValueError("引っ越しが終わってから行ってください")


def clean(ids: list[str]) -> int:
    from . import separation

    _busy()
    pl = _places()
    bad = [i for i in ids if not pl.get(i, {}).get("clean")]
    if bad:
        raise ValueError("片づけられない項目です")
    if {"models", "whisper"} & set(ids):
        separation.stop_worker()
    freed = 0
    for i in ids:
        d, skip = pl[i]["dir"], {x.name for x in pl[i].get("skip", [])}
        before = _size(d.resolve())
        for x in list(d.iterdir()) if d.exists() else ():
            if x.name in skip:
                continue
            try:
                if x.is_dir():
                    shutil.rmtree(x, ignore_errors=True)
                elif i == "logs" and x.name == "app.log":
                    continue  # いま書いている記録は残す
                else:
                    x.unlink()
            except OSError:
                continue
        freed += before - _size(d.resolve())
    return max(0, freed)


class Mover:
    """別のドライブへ写して、確かめてから、元の場所につなぎ（ジャンクション）を置く。設定やほかの処理は何も変えなくてよい。"""

    def __init__(self) -> None:
        self.state: dict[str, Any] | None = None
        self.last: dict[str, Any] | None = None  # 直前の結果 {id, ok, error}
        self._stop = False

    def start(self, mid: str, dest: str) -> None:
        from . import player, separation

        if mid not in MOVABLE:
            raise ValueError("この項目は引っ越せません")
        _busy()
        link = MOVABLE[mid]()
        src = link.resolve()
        base = folder_ok(dest).resolve()
        dst = base / f"Hamoru Beat {mid}"
        if dst == src or src in dst.parents or dst in src.parents or config.DATA_DIR.resolve() in dst.parents:
            raise ValueError("いまと同じ場所です。別のフォルダを選んでください")
        if dst.exists() and any(dst.iterdir()):
            raise ValueError("移す先に同じ名前のフォルダがあります")
        total = _size(src)
        if shutil.disk_usage(base).free < total * 1.02 + 50_000_000:
            raise ValueError("移す先の空きが足りません")
        if mid == "library":
            player.engine.unload()
        separation.stop_worker()
        self._stop, self.last = False, None
        self.state = {"id": mid, "progress": 0}
        threading.Thread(target=self._run, args=(mid, link, src, dst, total), daemon=True, name="hamoru-move").start()

    def stop(self) -> None:
        self._stop = True

    def _run(self, mid: str, link: Path, src: Path, dst: Path, total: int) -> None:
        import _winapi

        moved = False
        try:
            done, files = 0, [p for p in src.rglob("*") if p.is_file()]
            for p in files:
                if self._stop:
                    raise InterruptedError
                q = dst / p.relative_to(src)
                q.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, q)
                if q.stat().st_size != p.stat().st_size:
                    raise OSError(f"写したファイルの大きさが合いません: {p.name}")
                done += p.stat().st_size
                self.state = {"id": mid, "progress": min(99, int(done / max(1, total) * 100))}
            dst.mkdir(parents=True, exist_ok=True)
            if len([p for p in dst.rglob("*") if p.is_file()]) != len(files):
                raise OSError("写したファイルの数が合いません")
            if link.resolve() != link.absolute() and link.is_dir() and os.path.realpath(link) != os.path.abspath(link):
                os.rmdir(link)  # 前に作ったつなぎ。中身は消えない
                _winapi.CreateJunction(str(dst), str(link))
                moved = True
                shutil.rmtree(src, ignore_errors=True)
            else:
                old = link.with_name(link.name + ".moving")
                os.replace(link, old)  # 使用中のファイルがあると、ここで断られる（何も変わらない）
                try:
                    _winapi.CreateJunction(str(dst), str(link))
                except OSError:
                    os.replace(old, link)
                    raise
                moved = True
                shutil.rmtree(old, ignore_errors=True)
            self.last = {"id": mid, "ok": True, "error": ""}
        except InterruptedError:
            self.last = {"id": mid, "ok": False, "error": "cancel"}
        except Exception as e:  # noqa: BLE001
            log.exception("引っ越し")
            self.last = {"id": mid, "ok": False, "error": str(e)[:200]}
        finally:
            if not moved:
                shutil.rmtree(dst, ignore_errors=True)
            self.state = None


mover = Mover()


# ---------- フォルダを開く ----------
def reveal(what: str, track_id: str = "", path: str = "") -> None:
    if what == "track":
        library.read_meta(track_id)
        p = library.track_dir(track_id)
    elif what == "path":  # 画面で選んだ書き出し先。フォルダだけを開く（ファイルは実行しない）
        p = Path(path)
        if not p.is_absolute() or not p.is_dir():
            raise ValueError("フォルダが見つかりません")
    elif what == "data":
        p = config.DATA_DIR
    elif what in _places():
        p = _places()[what]["dir"]
        p.mkdir(parents=True, exist_ok=True)
    else:
        raise ValueError("unknown place")
    subprocess.Popen(["explorer", str(p.resolve())])


# ---------- 記録と診断 ----------
LOGS = {"app": "app.log", "separation": "separation.log", "client": "client.log"}


def tail(name: str, size: int = 60_000) -> str:
    if name not in LOGS:
        raise ValueError("unknown log")
    try:
        with (config.LOG_DIR / LOGS[name]).open("rb") as f:
            f.seek(0, io.SEEK_END)
            f.seek(max(0, f.tell() - size))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def diagnose(note: str) -> str:
    """困ったときに送る ZIP。音声・歌詞・モデル・API キーは入れない。ユーザー名も伏せる。"""
    from . import player, separation

    home = str(Path.home())

    def mask(s: str) -> str:
        for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
            s = re.sub(re.escape(h), "~", s, flags=re.I)
        return re.sub(r"sk-ant-[\w-]+", "sk-***", s)

    s = config.load_settings()
    s.pop("anthropic_api_key", None)
    st = player.engine.status()
    info = {"version": __version__, "installed": config.INSTALLED, "platform": platform.platform(), "python": platform.python_version(),
            "devices": separation.detect_devices(), "output": st["output"], "player_error": st["error"],
            "models": [{k: m[k] for k in ("id", "file", "ready")} for m in model_files()], "tracks": len(library.list_tracks()), "settings": s}
    d = config.DATA_DIR / "diagnostics"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"HamoruBeat-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("info.json", mask(json.dumps(info, ensure_ascii=False, indent=2)))
        z.writestr("note.txt", note[:5000])
        for n, f in LOGS.items():
            z.writestr(f, mask(tail(n, 400_000)))
    return str(p)


# ---------- Windows と一緒に起動 ----------
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "HamoruBeat"


def autostart(on: bool | None = None) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    if on is not None:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                exe = Path(sys.executable).with_name("pythonw.exe")
                winreg.SetValueEx(k, _RUN_NAME, 0, winreg.REG_SZ, f'"{exe}" "{config.PROJECT_ROOT / "app.py"}"')
            else:
                try:
                    winreg.DeleteValue(k, _RUN_NAME)
                except FileNotFoundError:
                    pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN) as k:
            return str(config.PROJECT_ROOT).lower() in str(winreg.QueryValueEx(k, _RUN_NAME)[0]).lower()
    except OSError:
        return False


# ---------- 古いデータから戻す ----------
def _old_library(path: str) -> Path:
    p = Path(str(path).strip().strip('"'))
    for q in (p, p / "library", p / "data" / "library"):
        if p.is_absolute() and q.is_dir() and any((d / "meta.json").exists() for d in list(q.iterdir())[:2000]):
            if q.resolve() == config.LIBRARY_DIR.resolve():
                raise ValueError("いま使っているデータと同じフォルダです")
            return q
    raise ValueError("このフォルダには Hamoru Beat のデータがありません")


def find_old() -> str:
    """インストーラー版など、このパソコンにある別の Hamoru Beat のデータ。"""
    if sys.platform != "win32":
        return ""
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\Uninstall") as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        with winreg.OpenKey(k, winreg.EnumKey(k, i)) as s:
                            if "Hamoru Beat" in str(winreg.QueryValueEx(s, "DisplayName")[0]):
                                where = str(winreg.QueryValueEx(s, "InstallLocation")[0])
                                _old_library(where)
                                return where
                    except (OSError, ValueError):
                        continue
        except OSError:
            continue
    return ""


def old_info(path: str) -> dict[str, Any]:
    lib = _old_library(path)
    mine = {t["id"] for t in library.list_tracks()}
    n = new = ly = 0
    last = 0.0
    for d in lib.iterdir():
        try:
            m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("status") != "done":
            continue
        n += 1
        new += m.get("id") not in mine
        ly += (d / "lyrics.lrc").exists()
        last = max(last, float(m.get("created_at") or 0))
    return {"path": str(lib), "tracks": n, "new": new, "lyrics": ly, "last": last}


def restore_old(path: str) -> dict[str, int]:
    """ない曲は写し、同じ曲は足りない歌詞とジャケットだけを足す。いまあるものは上書きしない。"""
    lib = _old_library(path)
    added = filled = 0
    for d in lib.iterdir():
        if not re.fullmatch(r"[a-f0-9]{12}", d.name) or not (d / "meta.json").exists():
            continue
        try:
            m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("status") != "done":
            continue
        here = library.track_dir(d.name)
        if not here.exists():
            tmp = here.with_name(d.name + ".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            shutil.copytree(d, tmp)
            tmp.replace(here)
            added += 1
            continue
        if not (here / "meta.json").exists():
            continue
        patch: dict[str, Any] = {}
        if (d / "lyrics.lrc").exists() and not (here / "lyrics.lrc").exists():
            shutil.copy2(d / "lyrics.lrc", here)
            patch["has_lyrics"] = True
        old = next(iter(d.glob("cover.*")), None)
        if old and not library.cover_path(d.name):
            shutil.copy2(old, here)
            patch.update(has_cover=True, cover_source=m.get("cover_source"), cover_store_url=m.get("cover_store_url"),
                         cover_rev=int(time.time() * 1000))
        if patch:
            library.update_meta(d.name, **patch)
            filled += 1
    return {"added": added, "filled": filled}
