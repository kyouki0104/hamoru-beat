"""v1.5：新しい版のお知らせと一括更新（hamoru/updater.py）。"""
import pytest

from hamoru import updater as u

REL = {
    "tag_name": "v1.6.0", "html_url": "https://github.com/kyouki0104/hamoru-beat/releases/tag/v1.6.0", "name": "v1.6.0", "body": "notes",
    "assets": [
        {"name": "HamoruBeat-Setup-1.5.0.exe", "browser_download_url": "https://github.com/x/old.exe", "size": 1},
        {"name": "HamoruBeat-Setup-1.6.0.exe", "browser_download_url": "https://github.com/kyouki0104/hamoru-beat/releases/download/v1.6.0/HamoruBeat-Setup-1.6.0.exe",
         "size": 13000000, "digest": "sha256:abc123"},
    ],
}


def test_versions():
    assert u.parse_version("v1.10.0") == (1, 10, 0)
    assert u.is_newer("1.10.0", "1.9.9") and not u.is_newer("1.5.0", "1.5.0") and not u.is_newer("", "1.5.0")


def test_from_release_picks_matching_asset():
    info = u._from_release(REL)
    assert info["version"] == "1.6.0"
    assert info["asset"]["name"] == "HamoruBeat-Setup-1.6.0.exe" and info["asset"]["sha256"] == "abc123"


def test_host_check():
    assert u._host_ok("https://github.com/a/b.exe")
    assert u._host_ok("https://objects.githubusercontent.com/x")
    assert not u._host_ok("http://github.com/a")
    assert not u._host_ok("https://github.com.evil.example/a")


def test_check_uses_cache_and_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(u, "CACHE", tmp_path / "update.json")
    monkeypatch.setattr(u, "__version__", "1.5.0")
    calls = []

    class Resp:
        def raise_for_status(self): pass
        def json(self): return REL

    class Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url): calls.append(url); return Resp()

    monkeypatch.setattr(u.httpx, "Client", Client)
    monkeypatch.setattr(u, "INSTALLED", False)
    r = u.check()
    assert r["newer"] and r["latest"] == "1.6.0" and r["can_auto"] is False  # 開発版は自動で上書きしない
    u.check()
    assert len(calls) == 1  # 1 日 1 回まで


def test_download_refused_for_dev_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(u, "CACHE", tmp_path / "update.json")
    u._write_cache({"checked": 1, "latest": u._from_release(REL)})
    monkeypatch.setattr(u, "INSTALLED", False)
    with pytest.raises(RuntimeError):
        u.start_download()
