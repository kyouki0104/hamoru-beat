"""再生のなめらかさ（DEVLOG #115）：音割れ防止・次の曲の先読み・時間合わせの見直し。"""

import time

import numpy as np
import soundfile as sf

from hamoru import align, pitch, player


def _engine(stems, n):
    e = player.Engine()
    e.sr, e.stems, e.length = 48000, stems, n
    e.levels = {s: 1.0 for s in stems}
    e.cur_gain = {s: 1.0 for s in stems}
    e.playing, e.fade, e.fade_target, e.master, e.cur_master = True, 1.0, 1.0, 1.0, 1.0
    return e


def test_limiter_never_clips_and_is_smooth():
    n = 48000
    x = np.sin(2 * np.pi * 220 * np.arange(n) / 48000).astype("float32")[:, None].repeat(2, 1)
    x[: n // 2] *= 0.3
    e = _engine({"inst": x * 0.9, "lead": x * 0.9}, n)
    out = np.zeros((n, 2), dtype="float32")
    raw = x * 1.8
    for a in range(0, n, 480):
        e.render(out[a: a + 480], 480)
    assert np.abs(out).max() <= 1.0 + 1e-4
    g = out[:, 0][np.abs(raw[:, 0]) > 0.2] / raw[:, 0][np.abs(raw[:, 0]) > 0.2]
    assert np.allclose(g[:1000], 1.0, atol=1e-3)  # 小さい所はそのまま
    assert g[-1000:].max() < 0.6  # つぶすのではなく、全体を下げる
    assert np.abs(np.diff(out[:, 0])).max() < 0.06  # 急な段差がない


def test_single_full_scale_is_untouched():
    x = np.ones((960, 2), dtype="float32")
    e = _engine({"inst": x}, 960)
    out = np.zeros((480, 2), dtype="float32")
    e.render(out, 480)
    assert np.allclose(out, 1.0)


def test_prefetch_is_used(tmp_path, monkeypatch):
    p = tmp_path / "inst.wav"
    sf.write(str(p), np.zeros((4800, 2)), 48000)
    e = player.Engine()
    monkeypatch.setattr(e, "_ensure_stream", lambda: None)
    e.prefetch({"inst": p})
    ready = e._next[1]["inst"]
    monkeypatch.setattr(player, "_read_all", lambda *a: 1 / 0)  # 読み直さない
    e.load("x", {"inst": p})
    assert e.stems["inst"] is ready and e._next is None


def test_prefetch_ignored_when_file_changed(tmp_path, monkeypatch):
    p = tmp_path / "inst.wav"
    sf.write(str(p), np.zeros((4800, 2)), 48000)
    e = player.Engine()
    monkeypatch.setattr(e, "_ensure_stream", lambda: None)
    e.prefetch({"inst": p})
    time.sleep(0.02)
    sf.write(str(p), np.zeros((9600, 2)), 48000)
    e.load("x", {"inst": p})
    assert e.length == 9600


def test_align_rejects_stuck_result():
    assert align.fits([1.0, 3.2, 6.0, 9.1])
    assert not align.fits([36.8, 76.8, 76.8, 76.8])
    assert not align.fits([None, None, 4.0])


def test_to_lrc_keeps_translation_and_order():
    seg = [{"start": 1.0, "end": 2, "text": "a"}, {"start": 1.0, "end": 2, "text": "b"}, {"start": 5.0, "end": 6, "text": "c"}]
    from hamoru.lyrics import parse_lrc

    ly = parse_lrc(align.to_lrc(["a", "b", "c"], seg, trans={"c": "訳"})).lines
    assert [x.text for x in ly] == ["a", "b", "c"] and ly[2].translation == "訳" and ly[0].translation == ""


def test_pitch_in_another_process(tmp_path):
    t = np.arange(16000 * 2) / 16000
    p = tmp_path / "lead.wav"
    sf.write(str(p), 0.3 * np.sin(2 * np.pi * 440 * t), 16000)
    m = pitch._apart(p)
    assert m is not None and abs(np.nanmedian(m) - 69) < 0.2
