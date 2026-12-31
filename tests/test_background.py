"""v2.2：裏で動かす（DEVLOG #95）。"""
import asyncio
import ctypes
import sys
import threading

import pytest
from fastapi.testclient import TestClient

from hamoru import background, config, jukebox, relay
from hamoru.server import app
from test_jukebox import Fake, ids  # noqa: F401

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(background, "host", None)
    yield
    config.SETTINGS_PATH.unlink(missing_ok=True)


def test_parse():
    assert background.parse("Ctrl+Alt+Left") == (3, "key", 0x25)
    assert background.parse("Shift+MouseBack") == (4, "mouse", 4)
    assert background.parse("F5")[2] == 0x74
    for bad in ("", "Ctrl+", "Foo+A", "Ctrl+Ctrl+A", "あ"):
        with pytest.raises(ValueError):
            background.parse(bad)


def test_shortcut_settings():
    r = client.post("/api/shortcuts", json={"global": {"play": "Ctrl+Alt+P"}, "global_on": True}).json()
    assert r["shortcuts"]["global"]["play"] == "Ctrl+Alt+P" and r["shortcuts"]["global"]["next"] == "Ctrl+Alt+Right"
    assert client.post("/api/shortcuts", json={"global": {"play": "A"}}).status_code == 400  # 文字が打てなくなる
    assert client.post("/api/shortcuts", json={"global": {"play": "Shift+A"}}).status_code == 400
    assert client.post("/api/shortcuts", json={"app": {"play": "A"}}).status_code == 200
    assert client.post("/api/shortcuts", json={"app": {"boom": "A"}}).status_code == 400
    r = client.delete("/api/shortcuts").json()
    assert r["shortcuts"]["global"]["play"] == "Ctrl+Alt+Space" and r["shortcuts"]["global_on"] is True


def test_settings_cannot_bypass_checks():
    client.post("/api/settings", json={"close": "boom", "shortcuts": {"global": {"play": "A"}}, "desk": {"size": 9999}})
    s = config.load_settings()
    assert s["close"] == "quit" and s["desk"]["size"] == 32 and s["shortcuts"]["global"]["play"] == "Ctrl+Alt+Space"


def test_desk_settings():
    seen = []
    background.notify, old = seen.append, background.notify
    try:
        r = client.post("/api/desk", json={"size": 500, "layout": "vinyl", "color": "#112233"}).json()
    finally:
        background.notify = old
    assert (r["size"], r["layout"], r["color"]) == (64, "vinyl", "#112233") and seen[0]["size"] == 64
    for bad in ({"layout": "x"}, {"color": "red"}, {"boom": 1}):
        assert client.post("/api/desk", json=bad).status_code == 400
    assert client.get("/desk").status_code == 200


def test_window_needs_app():
    assert client.post("/api/background/act", json={"action": "window"}).status_code == 409
    assert client.post("/api/background/show").status_code == 409
    assert client.post("/api/background/act", json={"action": "boom"}).status_code == 400


def test_actions(ids, monkeypatch):  # noqa: F811
    box = jukebox.Jukebox(Fake())
    monkeypatch.setattr(jukebox, "box", box)
    monkeypatch.setattr(background.player, "engine", box.engine)
    box.engine.status = lambda e=box.engine: {"playing": e.playing, "time": e.time, "track_id": e.track_id, "duration": 100.0}
    background.act("play")  # 曲がなければ何もしない
    assert not box.engine.playing
    box.start(ids[0], ids)
    background.act("play")
    assert not box.engine.playing
    background.act("forward")
    assert box.engine.time == 10
    background.act("mute")
    assert box.engine.master == 0 and box.prefs()["master"] == 0.85
    background.act("next")
    assert box.engine.master == 0  # 曲を替えてもミュートのまま
    background.act("volup")
    assert box.engine.master == 0.9 and not box.silent
    background.act("lead")
    assert box.engine.muted["lead"] is True
    box.flush()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows だけ")
def test_hotkeys_register_and_conflict():
    got, hit = [], threading.Event()
    a = background.Hotkeys(lambda n: (got.append(n), hit.set()))
    b = background.Hotkeys(lambda n: None)
    keys = {"global_on": True, "global": {"play": "Ctrl+Alt+Shift+F23", "next": "MouseBack"}}
    try:
        assert a.apply(keys) == {"play": "ok", "next": "ok"}
        assert b.apply({**keys, "global": {"play": "Ctrl+Alt+Shift+F23"}}) == {"play": "taken"}
        ctypes.windll.user32.PostThreadMessageW(a._tid, 0x0312, 1, 0)
        assert hit.wait(2) and got == ["play"]
        assert a.apply({**keys, "global_on": False}) == {}
        assert b.apply({**keys, "global": {"play": "Ctrl+Alt+Shift+F23"}}) == {"play": "ok"}
    finally:
        a.stop()
        b.stop()


def test_relay_takes_over_only_when_ui_is_quiet():
    class Hub:
        clients = {1}
        out: list = []

        async def broadcast(self, m):
            self.out.append(m)

    eng, now, hub = Fake(), [100.0], Hub()
    r = relay.Relay(hub, eng, lambda t: {"track_id": t, "lines": [], "offset": 0, "user_offset": 0.5}, clock=lambda: now[0])
    eng.track_id, eng.playing, eng.time = "a", True, 5.0
    go = lambda: asyncio.run(r.tick())  # noqa: E731
    r.from_ui({"type": "lyrics", "track_id": "a"})
    assert r.from_ui({"type": "state", "track_id": "a"})
    assert not r.from_ui({"type": "state", "track_id": None})  # 曲を選んでいない画面は無視する
    go()
    assert hub.out == []  # 画面が流している
    now[0] += 1
    go()
    assert hub.out == [{"type": "state", "t": 5.0, "playing": True, "offset": 0.5, "rate": 1.0}]  # 同じ曲の歌詞は送り直さない
    now[0] += 0.2
    eng.time += 0.2
    go()
    assert len(hub.out) == 1  # 予想どおり進んでいる
    eng.track_id, eng.time = "b", 0.0
    now[0] += 0.2
    go()
    assert [m["type"] for m in hub.out[1:]] == ["lyrics", "state"] and hub.out[1]["track_id"] == "b"
