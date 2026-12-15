"""新しい版のお知らせと一括更新（v1.5・DEVLOG #74）。

1. 起動時に GitHub の「いちばん新しい Release」を調べる（1 日 1 回まで。送るのは問い合わせだけで、曲や設定は送らない）
2. 新しい版があれば、画面の上に「今すぐ更新」を出す
3. 押すと、Release に付いているインストーラーをアプリの中でダウンロードし（進み具合を表示）、
   大きさと SHA-256（GitHub が公開している値）を確かめてから、インストーラーを「同じ場所に上書き」で動かし、アプリは閉じる。
   インストーラーは終わるとアプリを開き直す。曲・歌詞・設定（data）はそのまま残る。

自分で Python を用意した開発版では、上書きすると作業中のコードを壊すので、お知らせだけにする。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from . import __version__
from .config import DATA_DIR, INSTALLED, PROJECT_ROOT

REPO = "kyouki0104/hamoru-beat"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
CACHE = DATA_DIR / "update.json"
DL_DIR = DATA_DIR / "updates"
CHECK_EVERY = 24 * 3600
ASSET_RE = re.compile(r"^HamoruBeat-Setup-(\d+\.\d+\.\d+)\.exe$")
ALLOWED_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
UA = f"HamoruBeat/{__version__} (+https://github.com/{REPO})"

_lock = threading.Lock()
_dl: dict = {"state": "idle"}  # idle / downloading / ready / failed


def parse_version(v: str) -> tuple[int, ...]:
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", (v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def is_newer(latest: str, current: str | None = None) -> bool:
    # 既定値は呼んだときの版（定義したときに固定すると、テストで版を差し替えても効かない）
    return parse_version(latest) > parse_version(current or __version__)


def _read_cache() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_cache(d: dict) -> None:
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _from_release(rel: dict) -> dict:
    """GitHub の Release の情報から、使うところだけを取り出す。"""
    tag = rel.get("tag_name", "")
    asset = None
    for a in rel.get("assets", []):
        m = ASSET_RE.match(a.get("name", ""))
        if m and m.group(1) == tag.lstrip("v"):
            asset = a
            break
    out = {"version": tag.lstrip("v"), "url": rel.get("html_url", ""), "name": rel.get("name", ""),
           "published": rel.get("published_at", ""), "notes": (rel.get("body") or "")[:4000]}
    if asset:
        digest = asset.get("digest") or ""
        out["asset"] = {"name": asset["name"], "url": asset.get("browser_download_url", ""), "size": int(asset.get("size") or 0),
                        "sha256": digest.split(":", 1)[1] if digest.startswith("sha256:") else ""}
    return out


def check(force: bool = False) -> dict:
    """新しい版があるかを調べる。ネットにつながらないときは、前回の結果か「わからない」を静かに返す。"""
    cache = _read_cache()
    now = time.time()
    if not force and cache.get("checked") and now - cache["checked"] < CHECK_EVERY and cache.get("latest"):
        latest = cache["latest"]
    else:
        try:
            with httpx.Client(timeout=8, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"}) as c:
                r = c.get(API)
                r.raise_for_status()
                latest = _from_release(r.json())
            cache = {"checked": now, "latest": latest}
            _write_cache(cache)
        except (httpx.HTTPError, ValueError, KeyError):
            latest = cache.get("latest") or {}
    newer = bool(latest.get("version")) and is_newer(latest["version"])
    return {
        "current": __version__,
        "latest": latest.get("version", ""),
        "newer": newer,
        "url": latest.get("url", ""),
        "notes": latest.get("notes", "") if newer else "",
        "can_auto": newer and INSTALLED and bool(latest.get("asset")) and sys.platform == "win32",
        "size": (latest.get("asset") or {}).get("size", 0),
        "installed": INSTALLED,
    }


def _host_ok(url: str) -> bool:
    host = urlparse(url).hostname or ""
    return urlparse(url).scheme == "https" and any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def status() -> dict:
    with _lock:
        return dict(_dl)


def _set(**kw) -> None:
    with _lock:
        _dl.update(kw)


def start_download() -> dict:
    """インストーラーのダウンロードを裏で始める。"""
    info = (_read_cache().get("latest") or {})
    asset = info.get("asset")
    if not (INSTALLED and asset and is_newer(info.get("version", ""))):
        raise RuntimeError("この版では自動で更新できません。ダウンロードのページから入れてください")
    if not _host_ok(asset["url"]) or not ASSET_RE.match(asset["name"]):
        raise RuntimeError("ダウンロード先を確かめられませんでした")
    with _lock:
        if _dl.get("state") == "downloading":
            return dict(_dl)
        _dl.clear()
        _dl.update(state="downloading", version=info["version"], done=0, total=asset["size"])
    threading.Thread(target=_download, args=(asset, info["version"]), daemon=True).start()
    return status()


def _download(asset: dict, version: str) -> None:
    DL_DIR.mkdir(parents=True, exist_ok=True)
    dest = DL_DIR / asset["name"]
    part = dest.with_suffix(".part")
    h = hashlib.sha256()
    try:
        with httpx.Client(timeout=httpx.Timeout(30, read=60), headers={"User-Agent": UA}, follow_redirects=True) as c:
            with c.stream("GET", asset["url"]) as r:
                r.raise_for_status()
                if not _host_ok(str(r.url)):
                    raise RuntimeError("ダウンロード先を確かめられませんでした")
                done = 0
                with part.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 16):
                        f.write(chunk)
                        h.update(chunk)
                        done += len(chunk)
                        _set(done=done)
        if asset["size"] and done != asset["size"]:
            raise RuntimeError("ダウンロードしたファイルの大きさが合いません")
        if asset.get("sha256") and h.hexdigest() != asset["sha256"].lower():
            raise RuntimeError("ダウンロードしたファイルが壊れています（SHA-256 が合いません）")
        part.replace(dest)
        _set(state="ready", path=str(dest), done=done)
    except Exception as e:  # noqa: BLE001
        part.unlink(missing_ok=True)
        _set(state="failed", error=str(e)[:200])


def install_and_quit() -> None:
    """ダウンロードしたインストーラーを、今の場所に上書きする形で動かし、アプリを閉じる。"""
    st = status()
    if st.get("state") != "ready":
        raise RuntimeError("インストーラーのダウンロードが終わっていません")
    exe = Path(st["path"])
    if exe.parent != DL_DIR or not ASSET_RE.match(exe.name) or not exe.exists():
        raise RuntimeError("インストーラーが見つかりません")
    args = [str(exe), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", f"/DIR={PROJECT_ROOT}", "/UPDATE=1"]
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP（アプリが閉じても続くように）
    subprocess.Popen(args, creationflags=flags if sys.platform == "win32" else 0, close_fds=True)
