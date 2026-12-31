"""歌単の共有画像・手で足した曲・キー変更・A-B リピート（DEVLOG #120）。"""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from hamoru import background, board, player, qr
from hamoru.server import app
from hamoru.stretch import stretch

client = TestClient(app)
SR = 48000


@pytest.fixture(autouse=True)
def clean():
    yield
    board.PATH.unlink(missing_ok=True)


def tone(hz, sec=4.0):
    t = np.arange(int(SR * sec)) / SR
    return np.repeat((0.3 * np.sin(2 * np.pi * hz * t)).astype("float32")[:, None], 2, axis=1)


def peak_hz(x):
    y = x[SR: SR * 2, 0]
    return np.argmax(np.abs(np.fft.rfft(y * np.hanning(len(y)))))


@pytest.mark.parametrize("key", [-12, -2, 3, 12])
def test_key_changes_pitch_only(key):
    a = {"lead": tone(440), "inst": tone(660)}
    out = stretch(a, 1.0, SR, key)
    for s, hz in (("lead", 440), ("inst", 660)):
        assert len(out[s]) == len(a[s])
        assert abs(peak_hz(out[s]) - hz * 2 ** (key / 12)) < 6
    assert abs(len(stretch(a, 2.0, SR, key)["lead"]) - 2 * SR) <= 1


def engine():
    e = player.Engine()
    e.sr, e.stems, e.track_id, e.length = SR, {"inst": tone(440, 10)}, "x", SR * 10
    e.playing, e.fade, e.fade_target = True, 1.0, 1.0
    return e


def run(e, sec):
    for _ in range(int(sec * SR / 480)):
        e.render(np.zeros((480, 2), dtype="float32"), 480)


def test_loop_returns_to_a_and_can_be_left():
    e = engine()
    with pytest.raises(ValueError):
        e.set_loop(2.0, 2.5)
    e.pos = 2 * SR
    assert e.set_loop(2.0, 4.0)["loop"] == [2.0, 4.0]
    run(e, 3.0)
    assert e.playing and 2.8 < e.pos / SR < 3.05  # 2 秒で B、残り 1 秒ぶん A から進む
    e.pos = int(5.1 * SR)
    e.set_loop(3.0, 5.0)  # 再生中に B を押した（もう少し進んでいる）→ すぐ A へ
    run(e, 0.5)
    assert 3.3 < e.pos / SR < 3.6
    e.pos = 6 * SR  # B の後ろへ自分で移ったら、そのまま進む
    run(e, 1.0)
    assert 6.9 < e.pos / SR < 7.1
    e.pos = 0
    e.set_loop(5.0, 99.0)  # 曲の終わりまで選んでも、終わらずに戻る
    e.pos = 9 * SR
    run(e, 2.0)
    assert e.playing and not e.ended and e.pos / SR < 7
    assert e.set_loop()["loop"] is None


def test_manual_songs():
    r = client.post("/api/board/manual", json={"title": " まだない曲 ", "artist": "誰か", "tags": ["流行"]}).json()
    t = r["track_id"]
    assert client.post("/api/board/manual", json={"title": "まだない曲", "artist": "誰か"}).json()["track_id"] == t
    assert len(r["items"]) == 1 and r["items"][0]["title"] == "まだない曲" and r["items"][0]["manual"]
    assert r["today"] is None and board.draw() is None  # 流せない曲は、おすすめや抽選で流さない
    client.patch("/api/board/items", json={"track_ids": [t], "title": "新しい名前", "artist": "", "note": "練習中"})
    i = board.view()["items"][0]
    assert (i["title"], i["artist"], i["note"], i["tags"]) == ("新しい名前", "", "練習中", ["流行"])
    client.patch("/api/board/items", json={"track_ids": [t], "title": "  "})
    assert board.view()["items"][0]["title"] == "新しい名前"
    assert client.post("/api/board/covers").json()["total"] == 0
    assert client.post("/api/board/manual", json={"title": " "}).status_code == 400
    assert client.post("/api/board/remove", json={"track_ids": [t]}).json()["items"] == []


@pytest.mark.parametrize("n,size", [(53, 29), (54, 33), (78, 33), (79, 37), (106, 37)])
def test_qr_versions(n, size):
    text = "https://" + "a" * (n - 8)
    m = qr.matrix(text)
    assert len(m) == size and all(v is not None for r in m for v in r)
    assert len(client.get("/api/qr", params={"text": text}).json()["rows"]) == size


def test_qr_refuses():
    assert client.get("/api/qr", params={"text": "https://" + "a" * 99}).status_code == 400
    assert client.get("/api/qr", params={"text": "javascript:1"}).status_code == 400


def test_save_as(tmp_path, monkeypatch):
    f = {"file": ("歌単.html", b"<p>")}
    monkeypatch.setattr(background, "host", None)
    assert client.post("/api/save", files=f).status_code == 409

    class Host:
        to = str(tmp_path / "歌単")

        def pick_save(self, name, kind):
            return self.to

    h = Host()
    monkeypatch.setattr(background, "host", h)
    assert client.post("/api/save", files=f).json()["path"].endswith("歌単.html")
    assert (tmp_path / "歌単.html").read_bytes() == b"<p>"
    h.to = ""
    assert client.post("/api/save", files=f).json() == {"path": ""}
    assert client.post("/api/save", files={"file": ("a.exe", b"x")}).status_code == 400


def test_take_keeps_the_key_it_was_sung_in(tmp_path):
    import soundfile as sf

    from hamoru import library, recorder

    src = tmp_path / "a.wav"
    sf.write(src, tone(440), SR)
    i = library.new_track(src, title="キー", artist="テスト")["id"]
    for s in ("lead", "inst"):
        sf.write(library.stem_path(i, s), tone(440), SR)
    library.update_meta(i, status="done", stems=["lead", "inst"])
    assert client.patch(f"/api/tracks/{i}", json={"key_shift": 13}).status_code == 422
    client.patch(f"/api/tracks/{i}", json={"key_shift": -3})
    assert library.key_of(i) == -3
    x = recorder.backing_mix(i, 1.0, 3.5, SR, -3)
    assert len(x) == int(2.5 * SR) and abs(peak_hz(x) - 440 * 2 ** (-3 / 12)) < 6
    assert abs(peak_hz(recorder.backing_mix(i, 1.0, 3.5, SR)) - 440) < 2


def test_paste_many():
    songs = [{"title": f"曲{n}", "artist": "A"} for n in range(300)] + [{"title": "曲0", "artist": "A"}, {"title": " "}]
    r = client.post("/api/board/manual/many", json={"songs": songs, "tags": ["流行"]}).json()
    assert len(r["items"]) == 300 and [i["title"] for i in r["items"][:2]] == ["曲0", "曲1"]
    assert len(client.post("/api/board/manual/many", json={"songs": songs[:5]}).json()["items"]) == 300


def test_board_look():  # 右側のパネル（#123）
    v = client.patch("/api/board", json={"look": {"who": " 遊 ", "bio": "a\nb" + "x" * 99, "scene": "dusk", "color": "#FF00aa", "dim": 500}}).json()["look"]
    assert (v["who"], v["scene"], v["color"], v["dim"], len(v["bio"])) == ("遊", "dusk", "#ff00aa", 90, 60)
    v = client.patch("/api/board", json={"look": {"scene": "../x", "color": "red;}", "x": "a", "skin": 3}, "name": "歌"}).json()
    assert v["name"] == "歌" and v["look"]["scene"] == "sky" and v["look"]["color"] == "" and v["look"]["x"] == 50 and v["look"]["who"] == "遊"
    png, mp4 = b"\x89PNG\r\n\x1a\n" + b"0" * 20, b"\0\0\0\x18ftypmp42" + b"0" * 20
    send = lambda k, d: client.post(f"/api/board/image/{k}", files={"file": ("a", d)})  # noqa: E731
    assert send("logo", png).json()["logo"] and send("bg", mp4).json()["bg_video"] is True
    assert send("bg", png).json()["bg_video"] is False and len(list(board.DATA_DIR.glob("board_bg.*"))) == 1
    assert send("logo", mp4).status_code == 400 and send("live", png).status_code == 404
    assert client.get("/api/board/image/bg").content == png
    assert client.delete("/api/board/image/bg").json()["bg"] is None and client.delete("/api/board/image/logo").json()["logo"] is None


def test_models_follow_device(monkeypatch):  # 設備ごとに、分離で本当に使うモデルを見る（#124）
    from hamoru import config, separation
    monkeypatch.setattr(separation, "detect_devices", lambda: {"cuda": True})
    for dev, table in (("auto", config.GPU_MODEL_PRESETS), ("cpu", config.MODEL_PRESETS)):
        got = {m["id"]: m["file"] for m in client.get(f"/api/models?device={dev}").json()}
        for q, suffix in (("low", "_low"), ("medium", ""), ("high", "_hq")):
            for k in ("vocals", "karaoke"):
                assert got.get(k + suffix, got[k]) == table[q][k]
