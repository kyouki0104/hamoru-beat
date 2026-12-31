"""v1.6：Python 側の再生エンジンの音の作り方（機器を使わずに確かめる・DEVLOG #80）。"""
import numpy as np

from hamoru.player import Engine


def _engine(seconds=1.0, sr=1000):
    e = Engine()
    e.sr = sr
    n = int(seconds * sr)
    e.stems = {"inst": np.full((n, 2), 0.5, dtype="float32"), "lead": np.full((n, 2), 0.25, dtype="float32")}
    e.length = n
    e.levels = {"inst": 1.0, "lead": 1.0}
    e.cur_gain = {"inst": 1.0, "lead": 1.0}
    e.master = e.cur_master = 1.0
    e.track_id = "x"
    return e


def _run(e, frames):
    out = np.zeros((frames, 2), dtype="float32")
    e.render(out, frames)
    return out


def test_fade_in_has_no_click():
    e = _engine()
    e.playing, e.fade_target = True, 1.0
    out = _run(e, 100)
    assert out[0, 0] < 0.1  # いきなり大きな音にならない
    assert abs(out[-1, 0] - 0.75) < 1e-5  # フェードが終わると 2 トラックの合計
    assert np.all(np.diff(out[:, 0]) >= -1e-6)


def test_pause_fades_out_then_stops():
    e = _engine()
    e.playing, e.fade, e.fade_target = True, 1.0, 1.0
    e.pause()
    out = _run(e, 50)
    assert out[-1, 0] == 0.0 and out[0, 0] > 0.5
    assert e.playing is False


def test_seek_while_playing_jumps_after_fade():
    e = _engine()
    e.playing, e.fade, e.fade_target = True, 1.0, 1.0
    e.seek(0.5)
    _run(e, 20)
    assert e.pos >= 500 and e.playing  # 移った先で鳴り続ける


def test_mute_and_end():
    e = _engine(seconds=0.1)
    e.playing, e.fade, e.fade_target = True, 1.0, 1.0
    e.set_stem("lead", muted=True)
    _run(e, 20)  # 音量の変化はなめらかに
    out = _run(e, 20)
    assert abs(out[0, 0] - 0.5) < 1e-5
    _run(e, 200)
    assert e.ended and not e.playing


def test_newer_load_wins(tmp_path, monkeypatch):
    import hamoru.player as P

    e = Engine()
    monkeypatch.setattr(e, "_ensure_stream", lambda: None)
    calls = []

    def fake_read(path, sr):
        calls.append(path)
        if path.name == "a.wav":  # 1 曲目を読んでいる間に、2 曲目が選ばれた
            e._load_no += 1
        return np.zeros((10, 2), dtype="float32")

    monkeypatch.setattr(P, "_read_stem", fake_read)
    e.load("first", {"inst": tmp_path / "a.wav"})
    assert e.track_id is None  # 古い読み込みは捨てる


class _FakeStream:
    active, latency = True, 0.01

    def __init__(self):
        self.closed = False

    def stop(self):
        pass

    def close(self):
        self.closed = True


def test_exclusive_output_is_released_when_idle():
    """排他では、止めて 5 秒たったら出力先を放す。再生中と共有モードでは放さない（DEVLOG #87）。"""
    e = _engine()
    e.stream = st = _FakeStream()
    e.want = {"device": "", "exclusive": False}
    assert not e.release_if_idle(0) and not e.release_if_idle(100)  # 共有
    e.want["exclusive"] = True
    e.playing = True
    assert not e.release_if_idle(100) and not e.release_if_idle(200)  # 再生中
    e.playing, e.pos = False, 300
    assert not e.release_if_idle(200) and not e.release_if_idle(204)
    e.playing = True
    assert not e.release_if_idle(204.5)  # 途中で再生したら数え直し
    e.playing = False
    assert not e.release_if_idle(205) and not e.release_if_idle(209)
    assert e.release_if_idle(210.1)
    assert st.closed and e.stream is None
    assert e.pos == 300 and e.stems and e.track_id == "x"  # 曲と位置はそのまま


def test_play_reopens_released_output(monkeypatch):
    e = _engine()
    e.want = {"device": "", "exclusive": True}
    monkeypatch.setattr(e, "_open", lambda: setattr(e, "stream", _FakeStream()))
    monkeypatch.setattr(e, "_watch", lambda: None)
    e.pos = 300
    st = e.play()
    assert st["playing"] and st["output"]["open"] and e.pos == 300
