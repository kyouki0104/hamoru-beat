"""Windows の「再生中」の表示（DEVLOG #86）。Windows の部分は偽物に替えて、知らせ方だけを確かめる。"""
from hamoru.nowplaying import Reporter


class FakeEngine:
    def __init__(self):
        self.st = {"track_id": None, "playing": False, "time": 0.0, "duration": 100.0}
        self.calls = []

    def status(self):
        return dict(self.st)

    def play(self):
        self.calls.append(("play",))

    def pause(self):
        self.calls.append(("pause",))

    def seek(self, sec):
        self.calls.append(("seek", sec))


class FakeBackend:
    def __init__(self):
        self.log = []

    def __getattr__(self, name):
        return lambda *a: self.log.append((name, *a))

    def take(self):
        out, self.log = self.log, []
        return out


def _make(meta):
    e, now = FakeEngine(), [100.0]
    r = Reporter(e, lambda _id: meta, clock=lambda: now[0])
    r.backend = FakeBackend()
    return e, now, r


def test_shows_track_then_only_changes():
    meta = {"title": "曲", "artist": "人", "has_cover": True, "cover_rev": 5}
    e, now, r = _make(meta)
    r.tick()
    assert r.backend.take() == []  # 曲がないときは何も出さない
    e.st.update(track_id="a", playing=True)
    r.tick()
    got = r.backend.take()
    assert got[0][:3] == ("show", "曲", "人") and got[0][3].endswith("/a/cover?v=5")
    assert got[1:] == [("status", True), ("timeline", 0.0, 100.0)]
    now[0] += 0.5
    e.st["time"] = 0.5
    r.tick()
    assert r.backend.take() == []  # 普通に進んでいるだけなら知らせない
    now[0] += 0.5
    e.st["time"] = 60.0
    r.tick()
    assert r.backend.take() == [("timeline", 60.0, 100.0)]  # 位置を移した
    e.st["playing"] = False
    r.tick()
    assert r.backend.take() == [("status", False), ("timeline", 60.0, 100.0)]


def test_edit_and_unload():
    meta = {"title": "曲", "artist": "", "has_cover": False}
    e, now, r = _make(meta)
    e.st["track_id"] = "a"
    r.tick()
    assert r.backend.take()[0] == ("show", "曲", "", None)
    meta["title"] = "新しい名前"
    now[0] += 5
    r.tick()
    assert r.backend.take() == [("show", "新しい名前", "", None)]
    e.st["track_id"] = None
    r.tick()
    r.tick()
    assert r.backend.take() == [("hide",)]


def test_buttons():
    e, _, r = _make({})
    r.on_button("Next")  # 対応していないキーは無視
    r.on_seek(12.5)
    assert e.calls == [("seek", 12.5)]
