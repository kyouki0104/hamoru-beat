"""分離済みの曲の取り込み（DEVLOG #91）。"""
import io

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from hamoru import importer, library, separation
from hamoru.server import app

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(importer, "fill_missing", lambda t: None)


def _audio(sec=3.0, fmt="WAV", sr=44100):
    t = np.arange(int(sec * sr)) / sr
    b = io.BytesIO()
    sf.write(b, np.stack([np.sin(2 * np.pi * 440 * t) * 0.3] * 2, axis=1), sr, format=fmt)
    return b.getvalue()


def test_import_full_song():
    c = TestClient(app)
    r = c.post("/api/import", data={"title": "曲", "artist": "人"}, files={
        "inst": ("伴奏.flac", _audio(fmt="FLAC")), "lead": ("人声.wav", _audio()), "backing": ("和声.mp3", _audio(fmt="MP3")),
        "lyrics": ("a.lrc", "[00:01.00]你好".encode("gb18030")), "cover": ("c.png", PNG)})
    assert r.status_code == 200, r.text
    t = r.json()["track"]
    assert t["stems"] == ["lead", "backing", "inst"] and t["status"] == "done" and r.json()["warnings"] == []
    assert t["has_cover"] and t["has_lyrics"] and abs(t["duration"] - 3) < 0.2
    for s in t["stems"]:
        assert sf.info(str(library.stem_path(t["id"], s))).format == "WAV"
    data, _ = sf.read(str(library.stem_path(t["id"], "inst")))
    assert 0.29 < abs(data).max() < 0.31  # 音量が変わっていない
    assert c.get(f"/api/tracks/{t['id']}/lyrics").json()["lines"][0]["text"] == "你好"


def test_inst_only_and_warnings():
    c = TestClient(app)
    r = c.post("/api/import", data={"title": "x"}, files={"inst": ("a.wav", _audio())}).json()
    assert r["track"]["stems"] == ["inst"]
    r = c.post("/api/import", data={"title": "x"}, files={
        "inst": ("a.wav", _audio()), "lead": ("b.wav", _audio(5)), "lyrics": ("a.txt", b"hello\nworld")}).json()
    assert len(r["warnings"]) == 2 and r["track"]["has_plain_lyrics"]


@pytest.mark.parametrize("data,files", [
    ({"title": ""}, {"inst": ("a.wav", _audio())}),
    ({"title": "x"}, {"inst": ("a.wav", b"not audio")}),
    ({"title": "x"}, {"inst": ("a.ncm", b"x")}),
    ({"title": "x"}, {"inst": ("a.wav", _audio()), "cover": ("c.png", b"not image")}),
])
def test_bad_input_leaves_nothing(data, files):
    before = set(p.name for p in library.LIBRARY_DIR.iterdir()) if library.LIBRARY_DIR.exists() else set()
    assert TestClient(app).post("/api/import", data=data, files=files).status_code == 400
    after = set(p.name for p in library.LIBRARY_DIR.iterdir()) if library.LIBRARY_DIR.exists() else set()
    assert after == before


def test_decode_text():
    for text, enc in (("[00:01]我爱你", "gb18030"), ("[00:01]君の声が聞こえる", "cp932"), ("[00:01]漢字 かな", "utf-8-sig"), ("[00:01]你好", "utf-16")):
        assert importer.decode_text(text.encode(enc)) == text


def test_worker_dies_with_the_app():
    """アプリが強制終了されたとき、分離プロセスが残らない。"""
    import os
    import subprocess
    import sys
    import time
    if os.name != "nt":
        pytest.skip("Windows only")
    code = ("import subprocess,sys,os;from hamoru import separation as s;"
            "p=subprocess.Popen([sys._base_executable,'-c','import time;time.sleep(60)']);"
            "assert s._tie_to_app(p.pid);print(p.pid,flush=True);os._exit(0)")
    pid = int(subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE, timeout=30).stdout)
    time.sleep(0.5)
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True).stdout
    assert str(pid).encode() not in out
