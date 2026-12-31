"""分離の一時停止・取り消し・やり直し・起動時の片づけ（DEVLOG #90）。本物の分離は動かさない。"""
import subprocess
import sys
import time

import pytest

from hamoru import library, separation


def _track(tmp_path, title, **meta):
    src = tmp_path / f"{title}.wav"
    src.write_bytes(b"RIFF")
    t = library.new_track(src, title=title)
    return library.update_meta(t["id"], **meta)["id"]


def _wait(cond, sec=10):
    end = time.time() + sec
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def jobs(monkeypatch):
    """1 曲 0.6 秒かかる、偽の分離。"""
    ran = []

    def fake(track_id, options):
        library.update_meta(track_id, status="processing", progress=10)
        for _ in range(12):
            separation._check(track_id)
            separation._running.wait()
            time.sleep(0.05)
        ran.append(track_id)
        library.update_meta(track_id, status="done", progress=100)

    monkeypatch.setattr(separation, "_run_job", fake)
    yield ran
    separation.resume()
    assert _wait(lambda: separation._jobs.unfinished_tasks == 0)


def test_cancel_current_and_waiting(tmp_path, jobs):
    a, b, c = (_track(tmp_path, n) for n in ("a", "b", "c"))
    for t in (a, b, c):
        separation.submit(t, {})
    assert _wait(lambda: separation.state()["current"] == a)
    for t in (a, b):
        separation.cancel(t)
        library.delete_track(t)
    assert _wait(lambda: jobs == [c])  # 消した曲は動かず、残りは続く
    assert not library.track_dir(a).exists() and not library.track_dir(b).exists()


def test_pause_holds_waiting_songs(tmp_path, jobs):
    separation.pause()
    a = _track(tmp_path, "a")
    separation.submit(a, {})
    time.sleep(0.4)
    assert jobs == [] and separation.state()["paused"]
    separation.resume()
    assert _wait(lambda: jobs == [a])


def test_recover_and_retry(tmp_path, jobs, monkeypatch):
    finished = []
    monkeypatch.setattr(separation, "_finish", lambda t: (finished.append(t), library.update_meta(t, status="done")))
    half = _track(tmp_path, "half", status="processing", progress=40)
    ready = _track(tmp_path, "ready", status="processing", progress=96, stems=["lead", "inst"])
    for s in ("lead", "inst"):
        library.stem_path(ready, s).write_bytes(b"x")
    done = _track(tmp_path, "done", status="done")
    separation.recover()
    assert _wait(lambda: finished == [ready])
    m = library.read_meta(half)
    assert m["status"] == "error" and m["error"] == separation.INTERRUPTED
    with pytest.raises(ValueError):
        separation.retry(done)
    separation.retry(half)
    assert _wait(lambda: jobs == [half])
    assert library.read_meta(half)["error"] is None


def test_freeze_stops_and_continues_a_real_process():
    code = "import time\nwhile True:\n print('x', flush=True); time.sleep(0.02)"
    p = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-c", code], stdout=subprocess.PIPE)
    n = [0]
    import threading
    threading.Thread(target=lambda: [n.__setitem__(0, n[0] + 1) for _ in p.stdout], daemon=True).start()
    try:
        assert _wait(lambda: n[0] > 3)
        separation._suspend(p.pid, True)
        time.sleep(0.3)
        held = n[0]
        time.sleep(0.4)
        assert n[0] == held
        separation._suspend(p.pid, False)
        assert _wait(lambda: n[0] > held + 3)
    finally:
        separation._terminate(p.pid)
        assert p.wait(5) == 1 or p.returncode == -9
