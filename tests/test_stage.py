"""v2.3：配信まわり（DEVLOG #96）。"""
import datetime
import io
import random

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from hamoru import board, config, jukebox, library, player, stage
from hamoru.server import app
from test_jukebox import Fake, ids  # noqa: F401

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean():
    board._recent.clear()
    yield
    for p in (config.SETTINGS_PATH, board.PATH):
        p.unlink(missing_ok=True)
    for s in ("live_bg", "board_avatar"):
        stage.drop_image(s)


def png():
    b = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(b, "PNG")
    return b.getvalue()


def test_board(ids):  # noqa: F811
    a, b, c = ids
    r = client.post("/api/board/items", json={"track_ids": [a, b, a, "ffffffffffff"], "tags": ["流行", " 流行 ", ""]}).json()
    assert r["added"] == 2 and r["tags"] == {"流行": 2} and r["artists"] == {"遊星": 2}
    assert client.post("/api/board/items", json={"track_ids": [a, c], "tags": ["慢歌"]}).json()["added"] == 1
    r = client.patch("/api/board/items", json={"track_ids": [b], "learn": True, "hide": True, "note": "升一个调"}).json()
    it = {i["track_id"]: i for i in r["items"]}
    assert it[a]["tags"] == ["流行", "慢歌"] and it[b]["learn"] and it[b]["note"] == "升一个调" and it[b]["tags"] == ["流行"]
    assert [i["track_id"] for i in client.post("/api/board/order", json={"track_ids": [c, a]}).json()["items"]] == [c, a, b]
    assert [i["track_id"] for i in client.post("/api/board/order", json={}).json()["items"]] == [a, b, c]
    assert client.post("/api/board/tags", json={"old": "流行", "new": "慢歌"}).json()["tags"] == {"慢歌": 3}
    assert client.patch("/api/board", json={"name": "今晚唱"}).json()["name"] == "今晚唱"
    library.delete_track(c)
    assert len(client.get("/api/board").json()["items"]) == 2
    assert len(client.post("/api/board/remove", json={"track_ids": [a]}).json()["items"]) == 1
    assert library.read_meta(a)  # 曲は残る


def test_draw_and_today(ids):  # noqa: F811
    a, b, c = ids
    board.add(ids)
    board.edit([b], {"hide": True, "tags": ["民谣"]})
    got = [board.draw(rng=random.Random(i))["track_id"] for i in range(6)]
    assert b not in got and all(x != y for x, y in zip(got, got[1:]))  # 非公開は出ず、続けて同じ曲にならない
    assert client.get("/api/board/draw", params={"tag": "民谣"}).status_code == 404
    board.edit([c], {"rec": True})
    d = datetime.date(2026, 12, 31)
    assert board.today(board.view()["items"], d) == c


def test_broken_board_is_kept():
    board.PATH.write_text("{oops", encoding="utf-8")
    assert board.view()["items"] == []
    bad = board.PATH.with_suffix(".broken.json")
    assert bad.exists()
    bad.unlink()


def test_live_settings_and_background():
    r = client.post("/api/settings", json={"live": {"style": "bar", "font_size": 999, "zoom": 1.25}}).json()["live"]
    assert (r["style"], r["font_size"], r["zoom"]) == ("bar", 200, 1.25)
    assert client.post("/api/settings", json={"live": {"style": "x"}}).status_code == 400
    assert client.post("/api/settings", json={"live": {"primary": "red;}"}}).status_code == 400
    assert client.post("/api/live/background", files={"file": ("a.png", b"not an image")}).status_code == 400
    with client.websocket_connect("/ws/live") as ws:
        ws.receive_json()
        r = client.post("/api/live/background", files={"file": ("a.png", png())}).json()
        msg = next(m for m in (ws.receive_json() for _ in range(20)) if "live" in m)  # 曲の状態の知らせが先に届くことがある
        assert r["bg"] == "image" and msg["live"]["bg_rev"] == r["bg_rev"]  # OBS の画面へすぐ届く
    assert client.get("/api/live/background").content == png()
    assert client.delete("/api/live/background").json()["bg"] == "none"
    assert client.get("/api/live/background").status_code == 404
    assert client.post("/api/live/window", json={"on": True}).status_code == 409


def test_now(ids, monkeypatch):  # noqa: F811
    eng = Fake()
    monkeypatch.setattr(player, "engine", eng)
    eng.status = lambda: {"playing": True, "time": eng.time, "track_id": eng.track_id, "duration": 20.0}
    assert client.get("/api/now").json()["text"] == ""
    library.lyrics_path(ids[0]).write_text("[00:02.00]一行目\n[00:04.00]二行目", encoding="utf-8")
    eng.track_id, eng.time = ids[0], 3.0
    n = client.get("/api/now").json()
    assert (n["text"], n["next"], n["line"], n["progress"], n["title"]) == ("一行目", "二行目", 0, 0.5, "A")
    library.update_meta(ids[0], lyric_offset=1.5)  # ずれを直すとすぐ反映
    assert client.get("/api/now.txt").text == "二行目"


def test_sections_api(ids):  # noqa: F811
    t = ids[0]
    url = f"/api/tracks/{t}/sections"
    library.update_meta(t, duration=60.0)
    library.lyrics_path(t).write_text("[00:01.00]a\n[00:03.00]b\n[00:05.00]\n[00:20.00]c\n[00:40.00]d", encoding="utf-8")
    s = client.get(url, params={"suggest": True}).json()["sections"]
    assert [(x["start"], x["end"]) for x in s] == [(1, 20), (20, 40), (40, 60)]
    s[1]["on"] = False
    assert client.put(url, json={"sections": s[::-1]}).json()["sections"] == s
    assert client.get(url).json()["sections"] == s
    for bad in ([{"start": 0, "end": 5, "on": True}, {"start": 4, "end": 6, "on": True}], [{"start": 5, "end": 1, "on": True}], [{"start": 1}]):
        assert client.put(url, json={"sections": bad}).status_code == 400
    box = jukebox.Jukebox(Fake())
    box.start(t)
    assert box.engine.sections == s


def test_sections_change_harmony_while_playing():
    e = player.Engine()
    e.sr = 1000
    e.stems = {"backing": np.ones((3000, 2), dtype="float32"), "inst": np.zeros((3000, 2), dtype="float32")}
    e.length, e.playing, e.fade, e.fade_target, e.master, e.cur_master = 3000, True, 1.0, 1.0, 1.0, 1.0
    e.levels = {"backing": 0.5, "inst": 1.0}
    e.muted = {"backing": True}
    e.set_sections([{"start": 1.0, "end": 2.0, "on": True}])
    got = []
    for _ in range(30):
        out = np.zeros((100, 2), dtype="float32")
        e.render(out, 100)
        got.append(float(out[-1, 0]))
    assert got[5] == 0 and got[15] == pytest.approx(0.5) and got[25] == 0  # 区間の中だけ鳴る
