"""v2.1：続けて歌う（DEVLOG #94）。音の機器は使わず、エンジンの代わりを置いて確かめる。"""
import threading

import pytest
from fastapi.testclient import TestClient

from hamoru import config, jukebox, library, nowplaying
from hamoru.server import app

client = TestClient(app)


class Fake:
    def __init__(self):
        self.track_id, self.playing, self.time, self.ended = None, False, 0.0, False
        self.levels, self.muted, self.master, self.want = {}, {}, 0.0, None

    def stream_open(self):
        return False

    def load(self, tid, paths, levels=None, muted=None, key=0):
        self.track_id, self.playing, self.time, self.ended = tid, False, 0.0, False
        self.levels, self.muted = dict(levels), dict(muted)

    def set_sections(self, s):
        self.sections = s

    def play(self):
        self.playing, self.ended = True, False

    def pause(self):
        self.playing = False

    def seek(self, t):
        self.time = t

    def set_stem(self, s, level=None, muted=None):
        if level is not None:
            self.levels[s] = level
        if muted is not None:
            self.muted[s] = muted

    def set_master(self, v):
        self.master = v

    def status(self):
        return {"playing": self.playing, "time": self.time, "track_id": self.track_id}

    def finish(self):
        self.playing, self.ended = False, True


@pytest.fixture
def ids(tmp_path):
    out = []
    for n in "ABC":
        src = tmp_path / f"{n}.wav"
        src.write_bytes(b"x")
        m = library.new_track(src, title=n, artist="遊星")
        p = library.stem_path(m["id"], "inst")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        library.update_meta(m["id"], status="done", stems=["inst"])
        out.append(m["id"])
    yield out
    for t in out:
        library.delete_track(t)


@pytest.fixture
def box():
    jukebox.PATH.unlink(missing_ok=True)
    b = jukebox.Jukebox(Fake())
    b.set_prefs({"end": "stop", "muted": {"lead": False}})
    b.flush()
    yield b
    b.flush()
    jukebox.PATH.unlink(missing_ok=True)


def test_vocal_stays_off_on_next_song(box, ids):
    box.start(ids[0], ids)
    box.set_prefs({"muted": {"lead": True}, "levels": {"inst": 0.4}, "master": 0.5})
    assert box.next() == ids[1]
    assert box.engine.muted["lead"] is True and box.engine.levels["inst"] == 0.4 and box.engine.master == 0.5
    box.flush()
    again = jukebox.Jukebox(Fake()).prefs()  # アプリを開き直しても残る
    assert again["muted"]["lead"] is True and again["master"] == 0.5


def test_queue_first_then_context(box, ids):
    box.start(ids[0], ids)
    box.add([ids[2]])
    assert box.next() == ids[2] and box.state()["queue"] == []
    with pytest.raises(jukebox.NoTrack):
        box.next()
    assert box.engine.track_id == ids[2]


def test_prev_restarts_then_goes_back(box, ids):
    box.start(ids[0], ids)
    box.next()
    box.engine.time = 10
    assert box.prev() == ids[1] and box.engine.time == 0
    assert box.prev() == ids[0]


@pytest.mark.parametrize("end,want,playing", [("stop", 0, False), ("one", 0, True), ("next", 1, True)])
def test_what_happens_at_the_end(box, ids, end, want, playing):
    box.start(ids[0], ids)
    box.set_prefs({"end": end})
    box.engine.finish()
    box.tick()
    box.tick()  # 2 回見ても、進むのは 1 曲だけ
    assert box.engine.track_id == ids[want] and box.engine.playing is playing


def test_last_song_stops(box, ids):
    box.start(ids[2], ids)
    box.set_prefs({"end": "next"})
    box.engine.finish()
    box.tick()
    assert box.engine.track_id == ids[2] and not box.engine.playing


def test_queue_is_kept_and_deleted_song_is_skipped(box, ids):
    box.add(ids)
    b2 = jukebox.Jukebox(Fake())
    assert [q["track_id"] for q in b2.queue] == ids
    library.delete_track(ids[0])
    assert b2.next(play=True) == ids[1]


def test_broken_queue_file(box):
    jukebox.PATH.write_text("[1, 2", encoding="utf-8")
    assert jukebox.Jukebox(Fake()).queue == []


def test_api(ids):
    client.delete("/api/queue")
    q = client.post("/api/queue", json={"track_ids": ids[:2]}).json()["queue"]
    assert [x["title"] for x in q] == ["A", "B"]
    q = client.patch("/api/queue", json={"qids": [q[1]["qid"]]}).json()["queue"]
    assert [x["title"] for x in q] == ["B", "A"]
    q = client.delete(f"/api/queue/{q[0]['qid']}").json()["queue"]
    assert [x["title"] for x in q] == ["A"]
    assert client.post("/api/queue", json={"track_ids": ["none"]}).status_code == 404
    client.delete(f"/api/tracks/{ids[0]}")  # ライブラリから消すと列からも消える
    assert client.get("/api/queue").json()["queue"] == []
    assert client.post("/api/playback", json={"end": "bad"}).status_code == 400
    r = client.post("/api/player/cmd", json={"action": "stem", "stem": "lead", "muted": True})
    assert r.status_code == 200 and client.get("/api/playback").json()["muted"]["lead"] is True
    client.post("/api/playback", json={"muted": {"lead": False}})
    jukebox.box.flush()
    assert config.load_settings()["playback"]["muted"]["lead"] is False


def test_media_keys():
    done = threading.Event()
    rep = nowplaying.Reporter(Fake(), lambda _t: {}, jump={"Next": done.set})
    rep.on_button("Next")
    assert done.wait(2)
