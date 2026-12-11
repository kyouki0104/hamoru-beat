import os
import tempfile

os.environ["HAMORU_HOME"] = tempfile.mkdtemp(prefix="hamoru_test_")

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from hamoru import library
from hamoru.server import app

client = TestClient(app)


def _make_track() -> str:
    path = os.path.join(os.environ["HAMORU_HOME"], "tone.wav")
    sf.write(path, (0.2 * np.sin(2 * np.pi * 440 * np.arange(22050) / 22050)).astype("float32"), 22050)
    meta = library.new_track(__import__("pathlib").Path(path), title="テスト", artist="遊星")
    library.update_meta(meta["id"], status="done", stems=["lead", "inst"])
    return meta["id"]


def test_pages_and_system():
    assert client.get("/").status_code == 200
    assert client.get("/live").status_code == 200
    sys = client.get("/api/system").json()
    assert sys["version"] == "1.2.1"
    assert set(sys["presets"]) == {"low", "medium", "high"}


def test_settings_hide_api_key():
    s = client.post("/api/settings", json={"anthropic_api_key": "sk-test", "live": {"style": "glass"}}).json()
    assert "anthropic_api_key" not in s and s["has_api_key"] is True
    assert s["live"]["style"] == "glass" and s["live"]["font_size"] == 54  # 部分更新でも他の値は残る
    client.post("/api/settings", json={"anthropic_api_key": ""})


def test_reject_unsupported_file_and_bad_mode():
    r = client.post("/api/separate", files={"files": ("song.ncm", b"x")}, data={"mode": "harmony"})
    assert r.json()["skipped"][0]["reason"] == "対応していない形式です"
    r = client.post("/api/separate", files={"files": ("a.wav", b"x")}, data={"mode": "bad"})
    assert r.status_code == 400


def test_lyrics_and_manual_translation_roundtrip():
    tid = _make_track()
    assert client.get(f"/api/tracks/{tid}/lyrics").json()["has_lyrics"] is False
    assert client.put(f"/api/tracks/{tid}/lyrics", json={"lrc": "歌詞なし"}).status_code == 400
    r = client.put(f"/api/tracks/{tid}/lyrics", json={"lrc": "[00:01.00]Emm racks on racks\n[00:03.00]\n[00:05.00]Goal"}).json()
    assert len(r["lines"]) == 3
    r = client.post(f"/api/tracks/{tid}/translation", json={"lang": "ja", "text": "札束を積み上げて\nゴール"}).json()
    assert [l["translation"] for l in r["lines"]] == ["札束を積み上げて", "", "ゴール"]
    # 言語ごとに別々に保存される
    assert client.get(f"/api/tracks/{tid}/lyrics?lang=zh").json()["translated"] is False
    assert client.get(f"/api/tracks/{tid}").json()["has_lyrics"] is True


def test_track_patch_and_invalid_id():
    tid = _make_track()
    r = client.patch(f"/api/tracks/{tid}", json={"lyric_offset": 0.5, "lyric_color": "#8fd3ff"}).json()
    assert r["lyric_offset"] == 0.5
    assert client.get("/api/tracks/../../etc").status_code in (400, 404)
    assert client.get(f"/api/tracks/{tid}/stems/evil").status_code == 404


def test_websocket_relays_lyrics_to_overlay():
    with client.websocket_connect("/ws/live") as overlay, client.websocket_connect("/ws/live") as player:
        assert overlay.receive_json()["type"] == "settings"
        player.receive_json()
        player.send_json({"type": "lyrics", "title": "テスト", "lines": []})
        assert overlay.receive_json()["title"] == "テスト"
        player.send_json({"type": "state", "t": 12.3, "playing": True})
        assert overlay.receive_json()["t"] == 12.3


def test_ui_files_are_not_cached():
    # 更新後に古い見た目が残らないよう、画面のファイルは毎回確認させる（v1.2・DEVLOG #27）
    for path in ("/", "/assets/app.css", "/assets/app.js"):
        assert client.get(path).headers.get("cache-control") == "no-cache"
