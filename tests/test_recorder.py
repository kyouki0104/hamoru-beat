"""v2.4：録音（DEVLOG #97）。本物のマイクは開かず、時刻つきの偽の入力で確かめる。"""
import json
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from hamoru import jukebox, library, pitch, player, recorder
from hamoru.server import app

client = TestClient(app)
SR, N = 48000, 480


def song(tmp_path, sec=6.0, seed=0):
    src = tmp_path / "s.wav"
    src.write_bytes(b"x")
    m = library.new_track(src, title="テスト/曲", artist="遊星")
    rng = np.random.default_rng(seed)
    t = np.arange(int(SR * sec)) / SR
    gate = np.repeat(rng.random(int(sec * 4)) > .4, SR // 4)[: len(t)]
    lead = (np.sin(2 * np.pi * 330 * t) * gate * .4).astype("float32")
    inst = (rng.normal(0, .08, len(t))).astype("float32")
    for s, x in (("lead", lead), ("inst", inst)):
        sf.write(library.stem_path(m["id"], s), np.stack([x, x], 1), SR)
    library.update_meta(m["id"], status="done", stems=["lead", "inst"], duration=sec)
    return m["id"], lead, inst


class Rig:
    """出力とマイクを、同じ時計で 10 ms ずつ動かす。聞こえた音がそのままマイクに入る。"""

    def __init__(self, tmp_path, out_late=.030, in_late=.012):
        self.tid, self.lead, self.inst = song(tmp_path)
        self.e = player.Engine()
        self.e.sr, self.e._ensure_stream, self.e.stream_open = SR, lambda: None, lambda: True
        self.box = jukebox.Jukebox(self.e)
        self.mic = recorder.Mic()
        self.opened = []

        def open_(device, channel, sr, force_ch=0):
            self.opened.append(device)
            self.mic.sr, self.mic.ch, self.mic.pick, self.mic.force_ch, self.mic.stream = sr, 1, channel, force_ch, object()
            self.mic.last_at = time.monotonic()

        self.mic.open, self.mic.close = open_, lambda: setattr(self.mic, "stream", None)
        self.r = recorder.Recorder(self.e, self.box, self.mic)
        self.now, self.out_late, self.in_late = 100.0, out_late, in_late
        self.heard = np.zeros(SR * 60, dtype="float32")  # 時刻 100 秒からの、耳に届く音
        self.plugged = True

    def step(self, n=1):
        for _ in range(n):
            out = np.zeros((N, 2), dtype="float32")
            dac = self.now + self.out_late
            self.e._callback(out, N, NS(outputBufferDacTime=dac + np.random.uniform(-.0008, .0008)), None)
            i = round((dac - 100) * SR)
            self.heard[i:i + N] = out[:, 0]
            if self.plugged:
                adc = self.now - self.in_late
                i = round((adc - 100) * SR)
                x = self.heard[i:i + N] if i >= 0 else np.zeros(N, dtype="float32")
                self.mic.feed(x[:, None].copy(), adc + np.random.uniform(-.0008, .0008))
            self.now += N / SR

    def go(self, sec, wait=.05):
        self.step(round(sec * SR / N))
        time.sleep(wait)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(recorder, "DIR", tmp_path / "rec")
    monkeypatch.setattr(recorder, "TAIL_SEC", 0.01)
    monkeypatch.setattr(player.Engine, "_target_gain", lambda self, s, pos=None: 1.0 if s == "lead" else 0.0)  # 原唱だけを「歌」として聞かせる
    r = Rig(tmp_path)
    r.r.set_prefs({"countdown": False, "offset_ms": 0, "device": ""})
    yield r
    r.r.cancel()


def begin(rig, *a):
    rig.r.start(rig.tid, *a)
    for _ in range(50):
        if rig.r.state == "rec":
            return
        time.sleep(.02)
    raise AssertionError(rig.r.state)


def lag_of(voice, want):
    n = 1 << (len(voice) * 2).bit_length()
    c = np.fft.irfft(np.fft.rfft(voice, n) * np.conj(np.fft.rfft(want, n)), n)
    k = int(c.argmax())
    return (k - n if k > n // 2 else k) / SR * 1000


def test_voice_lands_where_it_was_sung(rig):
    begin(rig)
    rig.go(2)
    rig.r.pause(True)
    rig.go(1.3)  # 止めている間の音は入らない
    rig.r.pause(False)
    rig.go(2)
    with pytest.raises(ValueError):
        rig.box.next()  # 録音中は曲を替えられない
    st = rig.r.stop()
    t = recorder.read(st["last_take"])
    v, sr = sf.read(recorder.DIR / t["id"] / "voice.wav", always_2d=True)
    assert sr == SR and 3.8 < t["duration"] < 4.1 and v.shape[1] == 1
    want = rig.lead[: len(v)]
    assert abs(lag_of(v[: 2 * SR, 0], want[: 2 * SR])) < 1.0
    assert abs(lag_of(v[int(2.2 * SR):, 0], want[int(2.2 * SR):])) < 1.0  # 一時停止のあとも合っている
    i, _ = sf.read(recorder.DIR / t["id"] / "inst.wav", always_2d=True)
    assert np.allclose(i[:1000, 0], rig.inst[:1000], atol=1e-3)
    assert rig.r.state == "idle" and rig.box.hold == "" and rig.e.mic is None
    assert not (recorder.DIR / t["id"] / "mic.pcm").exists()


def test_range_stops_by_itself(rig):
    begin(rig, 1.0, 3.0)
    for _ in range(12):
        rig.go(.25, .05)
        if rig.r.state == "idle":
            break
    for _ in range(50):
        if rig.r.state == "idle":
            break
        time.sleep(.02)
    t = recorder.takes()[0]
    assert (t["begin"], t["end"], t["whole"]) == (1.0, 3.0, False)
    v, _ = sf.read(recorder.DIR / t["id"] / "voice.wav", always_2d=True)
    assert abs(lag_of(v[:, 0], rig.lead[SR: SR + len(v)])) < 1.0


def test_unplugged_mic_keeps_what_was_sung_and_can_be_swapped(rig, monkeypatch):
    monkeypatch.setattr(recorder, "LOST_SEC", .15)
    begin(rig)
    rig.go(1.5, 0)
    rig.plugged = False
    time.sleep(.3)
    assert "マイクが止まりました" in rig.r.status()["message"] and rig.r.state == "rec"
    rig.step(5)
    with pytest.raises(ValueError):
        rig.r.pause(False)
    rig.plugged = True
    rig.r.set_prefs({"device": "別のマイク"})
    assert rig.opened[-1] == "別のマイク"
    rig.r.pause(False)
    rig.go(1.5, 0)
    t = recorder.read(rig.r.stop()["last_take"])
    v, _ = sf.read(recorder.DIR / t["id"] / "voice.wav", always_2d=True)
    assert np.abs(v[SR // 2: SR]).max() > 0 or np.abs(rig.lead[SR // 2: SR]).max() == 0
    assert abs(lag_of(v[: SR, 0], rig.lead[: SR])) < 1.0
    assert abs(lag_of(v[int(1.9 * SR):, 0], rig.lead[int(1.9 * SR): len(v)])) < 1.0


def test_crash_leaves_a_take(rig):
    begin(rig)
    rig.go(2)
    rig.r._save_state()
    rig.r._gen += 1  # ここでアプリが落ちた
    rig.r.state, folder, rig.r.folder = "idle", rig.r.folder, None
    rig.mic.file.close()
    rig.mic.file = None
    assert recorder.recover() == 1
    t = json.loads((folder / "take.json").read_text(encoding="utf-8"))
    assert "途中まで" in t["warn"] and t["duration"] > 1.8
    v, _ = sf.read(folder / "voice.wav", always_2d=True)
    assert abs(lag_of(v[:, 0], rig.lead[: len(v)])) < 1.0


def test_cancel_and_too_short(rig):
    begin(rig)
    rig.go(.2)
    assert rig.r.stop()["last_take"] is None and list(recorder.DIR.iterdir()) == []
    begin(rig)
    rig.go(1)
    rig.r.cancel()
    assert recorder.takes() == [] and list(recorder.DIR.iterdir()) == []


@pytest.fixture
def take(tmp_path, monkeypatch):
    monkeypatch.setattr(recorder, "DIR", tmp_path / "rec")
    tid, lead, inst = song(tmp_path)
    d = recorder.DIR / "abcdefabcdef"
    d.mkdir(parents=True)
    late = np.concatenate([np.zeros(int(.12 * SR), dtype="float32"), lead])[: len(lead)]
    sf.write(d / "voice.wav", late, SR, subtype="PCM_24")
    sf.write(d / "inst.wav", np.stack([inst, inst], 1), SR, subtype="PCM_24")
    recorder._write({"id": d.name, "track_id": tid, "title": "テスト/曲", "artist": "", "created_at": time.time(), "begin": 0, "end": 6,
                     "duration": 6, "whole": True, "sr": SR, "channels": 1, "warn": "", "clean": False,
                     "mix": {"voice": 1.0, "inst": 0.5, "voice_muted": False, "inst_muted": False, "align_ms": 0}})
    return NS(id=d.name, dir=d, lead=lead, inst=inst, late=late)


def test_align_mix_and_export(take):
    r = client.post(f"/api/takes/{take.id}/align").json()
    assert abs(r["mix"]["align_ms"] - 120) <= 10
    client.patch(f"/api/takes/{take.id}/mix", json={"align_ms": 120})
    x, sr = recorder.mixdown(take.id)
    assert np.allclose(x[SR: 2 * SR, 0], take.lead[SR: 2 * SR] + take.inst[SR: 2 * SR] * .5, atol=2e-3)
    client.patch(f"/api/takes/{take.id}/mix", json={"inst": 1.5, "voice": 1.5, "inst_muted": True})
    files = client.post(f"/api/takes/{take.id}/export", json={"formats": ["wav", "mp3", "flac", "exe"]}).json()["files"]
    assert len(files) == 3 and all("/" not in f and f.startswith("テスト_曲") for f in files)
    for f in files:
        assert abs(sf.info(str(take.dir / "export" / f)).duration - 6) < .1
    assert client.post(f"/api/takes/{take.id}/export", json={"formats": []}).status_code == 400
    assert client.patch("/api/takes/..%2f..%2fx/mix", json={}).status_code in (400, 404)


def test_leak_removal(take):
    leak = np.convolve(take.inst, [0, 0, 0, .5, .2, -.1])[: len(take.inst)]
    sf.write(take.dir / "voice.wav", take.lead + leak, SR, subtype="PCM_24")
    r = client.post(f"/api/takes/{take.id}/leak", json={"on": True}).json()
    assert r["clean"] and recorder.voice_file(r) == "voice_clean.wav"
    v, _ = sf.read(take.dir / "voice_clean.wav")
    a = slice(SR, 5 * SR)
    before, after = np.std(leak[a]), np.std(v[a] - take.lead[a])
    assert after < before / 5  # 14 dB 以上減る
    assert client.post(f"/api/takes/{take.id}/leak", json={"on": False}).json()["clean"] is False


def test_preview_shift(take):
    e = player.Engine()
    e.sr = SR
    e.stems, e.length = {"lead": np.ones((1000, 2), dtype="float32")}, 1000
    e.playing, e.fade, e.fade_target, e.master, e.cur_master = True, 1.0, 1.0, 1.0, 1.0
    e.cur_gain = {"lead": 1.0}
    e.levels["lead"] = 1.0
    e.set_shift("lead", 300 / SR)
    out = np.zeros((500, 2), dtype="float32")
    e.render(out, 500)
    assert out[299, 0] == 0 and out[301, 0] == 1


def test_trash(take, monkeypatch):
    import shutil
    monkeypatch.setattr(recorder, "_recycle", shutil.rmtree)  # テストでは本物のごみ箱を使わない
    assert client.post("/api/takes/trash", json={"ids": [take.id, "000000000000"]}).json()["removed"] == 1
    assert client.get("/api/takes").json() == []


def test_measure_delay():
    rng = np.random.default_rng(1)
    ref = np.zeros((SR * 3, 1), dtype="float32")
    ref[SR // 2:: SR // 2] = 1
    mic = np.roll(ref, int(.047 * SR), axis=0) * .1 + rng.normal(0, 1e-4, ref.shape)
    assert recorder.measure_delay(mic, ref, SR) == 47
    assert recorder.measure_delay(rng.normal(0, .001, ref.shape), ref, SR) is None


def test_pitch(tmp_path):
    t = np.arange(SR * 2) / SR
    x = np.concatenate([np.sin(2 * np.pi * 220 * t) + .5 * np.sin(2 * np.pi * 440 * t), np.zeros(SR), np.sin(2 * np.pi * 659.26 * t)]) * .3
    m = pitch.contour(x.astype("float32"), SR)
    at = lambda s: m[int(s / .02)]  # noqa: E731
    assert at(1) == pytest.approx(57, abs=.1) and np.isnan(at(2.5)) and at(4) == pytest.approx(76, abs=.1)
    tid, *_ = song(tmp_path)
    d = client.get(f"/api/tracks/{tid}/pitch").json()
    got = [v for v in d["midi"] if v]
    assert d["hop"] == .02 and got and abs(np.median(got) - 64) < .2
    assert (library.track_dir(tid) / "pitch.json").exists()


def test_record_settings():
    assert client.post("/api/record/prefs", json={"offset_ms": 9999, "levels": {"inst": 9, "x": 1}}).json()["offset_ms"] == 500
    assert client.post("/api/record/prefs", json={"channel": "9"}).status_code == 400
    assert client.post("/api/record/stop").status_code == 400
    client.post("/api/record/prefs", json={"offset_ms": 0})
