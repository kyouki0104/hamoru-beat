"""AMD の GPU（DirectML・DEVLOG #125）。本物の GPU は使わず、選び方とやり直しだけを確かめる。"""

import pytest
from fastapi.testclient import TestClient

from hamoru import config, dml, separation
from hamoru.server import app

client = TestClient(app)
CARD = {"id": 1, "name": "AMD Radeon RX", "vendor": dml.AMD, "vram": 8 << 30}


@pytest.fixture
def pc(monkeypatch):
    def make(cuda=False, amd=True, ready=True):
        monkeypatch.setattr(separation, "detect_devices", lambda: {"cuda": cuda})
        monkeypatch.setattr(dml, "gpu", lambda: CARD if amd else None)
        monkeypatch.setattr(dml, "ready", lambda: ready)
    return make


def test_choice(pc):
    pc()
    assert [separation.resolve(d) for d in ("auto", "dml", "cpu")] == ["dml", "dml", "cpu"]
    pc(cuda=True)
    assert [separation.resolve(d) for d in ("auto", "dml")] == ["auto", "dml"]  # NVIDIA があれば、選んだときだけ
    for kw in ({"ready": False}, {"amd": False}):
        pc(**kw)
        assert separation.resolve("dml") == separation.resolve("auto") == "auto"


def test_picks_amd_with_most_memory(monkeypatch):
    cards = [{"id": 0, "name": "APU", "vendor": dml.AMD, "vram": 1}, {"id": 1, "name": "NVIDIA", "vendor": 0x10DE, "vram": 99}, {**CARD, "id": 2}]
    monkeypatch.delenv("HAMORU_DML_ANY", raising=False)
    monkeypatch.setattr(dml, "_gpu", False)
    monkeypatch.setattr(dml, "adapters", lambda: cards)
    assert dml.gpu()["id"] == 2 and dml.worker_env()["HAMORU_DML_ID"] == "2"
    assert "CUDA_VISIBLE_DEVICES" not in dml.worker_env()


def test_models_and_api(pc):
    pc()
    got = {m["id"]: m["file"] for m in client.get("/api/models?device=dml").json()}
    assert got == {k: config.DML_MODEL_PRESETS["high"][k] for k in ("vocals", "karaoke")}  # 品質が違っても同じ 2 つ
    assert client.get("/api/dml").json()["gpu"] == CARD["name"]
    pc(amd=False, ready=False)
    assert client.post("/api/dml").status_code == 400


def test_failed_install_leaves_nothing(pc, monkeypatch):
    class Bad:
        returncode, stderr = 1, "no network"
    monkeypatch.setattr(dml.subprocess, "run", lambda *a, **k: Bad())
    dml.state.update(running=True, error="")
    dml._install()
    assert dml.state["error"] and not dml.state["running"] and not dml.folder().exists()
    dml.state["error"] = ""


def test_crash_is_redone_on_cpu(monkeypatch, tmp_path):
    used = []

    class W:
        def __init__(self, device):
            self.device = device

        alive, close, send = (lambda s: True), (lambda s: None), (lambda s, job: None)

    def get(device):
        used.append(device)
        separation._reader = iter([] if device == "dml" else [{"type": "done", "stems": ["lead"]}])
        return W(device)

    monkeypatch.setattr(separation, "_get_worker", get)
    monkeypatch.setattr(separation, "audio_duration", lambda p: 10)
    monkeypatch.setattr(separation, "_finish", lambda t: used.append("done"))
    monkeypatch.setattr(separation, "_check", lambda t: None)
    monkeypatch.setattr(separation.library, "source_path", lambda t: tmp_path)
    monkeypatch.setattr(separation.library, "update_meta", lambda t, **k: None)
    separation._run_job("abcdef123456", {"device": "dml"})
    assert used == ["dml", "cpu", "done"]
