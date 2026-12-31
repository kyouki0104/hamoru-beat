"""v2.5：スマホのリモコン（DEVLOG #98）。実際にポートを開けて確かめる（この PC の中だけ）。"""
import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from hamoru import config, jukebox, library, player, qr, remote
from hamoru.server import app
from test_jukebox import Fake, ids  # noqa: F401

client = TestClient(app)


@pytest.fixture
def phone(monkeypatch):
    remote.pairing.__init__()
    r = remote.Remote()
    r.start("127.0.0.1", 0)
    box = jukebox.Jukebox(Fake())
    e = box.engine
    e.status = lambda: {"playing": e.playing, "time": e.time, "track_id": e.track_id, "duration": 60.0, "stems": ["inst"]}
    monkeypatch.setattr(jukebox, "box", box)
    monkeypatch.setattr(player, "engine", e)
    with httpx.Client(base_url=f"http://127.0.0.1:{r.port}") as c:
        for _ in range(100):
            if r.server.started:
                break
            import time
            time.sleep(.02)
        c.remote, c.box = r, box
        yield c
    box.flush()
    r.stop()
    remote.PATH.unlink(missing_ok=True)
    config.SETTINGS_PATH.unlink(missing_ok=True)


def pair(c):
    t = c.post("/pair", json={"code": remote.pairing.current(), "name": "Android"}).json()["token"]
    c.headers["Authorization"] = "Bearer " + t
    return t


def test_unpaired_phone_can_do_nothing(phone, ids):  # noqa: F811
    phone.box.start(ids[0], ids)
    for path in ("/state", "/lyrics", "/cover"):
        assert phone.get(path).status_code == 401
    assert phone.post("/act", json={"action": "next"}).status_code == 401
    assert phone.post("/volume", json={"value": 1}).status_code == 401
    assert phone.get("/state", headers={"Authorization": "Bearer x"}).status_code == 401
    assert phone.box.engine.track_id == ids[0]
    for path in ("/api/settings", "/api/tracks", "/api/record", "/docs", "/openapi.json", "/assets/app.js"):  # 本体の API は出ない
        assert phone.get(path).status_code == 404
    assert phone.get("/").status_code == 200 and "default-src 'none'" in phone.get("/").headers["content-security-policy"]


def test_pair_and_control(phone, ids):  # noqa: F811
    library.lyrics_path(ids[0]).write_text("[00:01.00]一行目", encoding="utf-8")
    phone.box.start(ids[0], ids)
    code = remote.pairing.current()
    token = pair(phone)
    assert token not in remote.PATH.read_text(encoding="utf-8")  # 合い鍵そのものは残さない
    assert phone.post("/pair", json={"code": code}).status_code == 403  # 番号は 1 回だけ
    s = phone.get("/state").json()
    assert s["title"] == "A" and s["playing"]
    assert phone.get("/lyrics").json()["lines"][0]["text"] == "一行目"
    assert phone.post("/act", json={"action": "next"}).json()["track_id"] == ids[1]
    assert phone.post("/act", json={"action": "lead"}).json()["muted"]["lead"] is True
    assert phone.post("/act", json={"action": "backing"}).json()["muted"]["backing"] is True
    assert phone.post("/act", json={"action": "play"}).json()["playing"] is False
    assert phone.post("/volume", json={"value": 5}).json()["volume"] == 1.0
    assert phone.post("/act", json={"action": "window"}).status_code == 400
    config.save_settings({"remote": {"volume": False}})
    assert phone.post("/volume", json={"value": .2}).status_code == 403
    phone.box.hold = "録音中"
    assert phone.post("/act", json={"action": "next"}).status_code == 409 and phone.get("/state").json()["locked"]
    remote.forget()
    assert phone.get("/state").status_code == 401


def test_guessing_is_limited(phone):
    code = remote.pairing.current()
    wrong = "000000" if code != "000000" else "111111"
    assert [phone.post("/pair", json={"code": wrong}).status_code for _ in range(6)] == [403] * 5 + [429]
    assert remote.pairing.code != code and phone.post("/pair", json={"code": remote.pairing.code}).status_code == 429


def test_code_expires(phone):
    code = remote.pairing.current()
    remote.pairing.until = 0
    assert phone.post("/pair", json={"code": code}).status_code == 403
    assert remote.pairing.current() and remote.pairing.until > 0


def test_strange_host_is_refused(phone):
    assert phone.get("/", headers={"Host": "evil.example"}).status_code == 403


def test_off_closes_the_port(phone):
    port = phone.remote.port
    phone.remote.stop()
    with socket.socket() as s:
        s.settimeout(1)
        assert s.connect_ex(("127.0.0.1", port)) != 0


def test_default_off_and_settings_guard():
    s = client.get("/api/remote").json()
    assert s["on"] is False and s["running"] is False and s["code"] == "" and s["qr"] == ""
    client.post("/api/settings", json={"remote": {"on": True}})
    assert config.load_settings()["remote"]["on"] is False


def test_qr_shape():
    m = qr.matrix("http://192.168.100.100:17891/#123456")
    assert len(m) == 29 and all(v is not None for r in m for v in r)
    with pytest.raises(ValueError):
        qr.matrix("x" * 107)  # 版 5 まで（DEVLOG #120）
