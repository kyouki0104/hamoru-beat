"""v1.5：インストーラーの「部品の準備」（hamoru/bootstrap.py）。"""
from pathlib import Path

from hamoru import bootstrap as b

ROOT = Path(__file__).resolve().parents[1]


def test_requirements_gpu_and_cpu(tmp_path):
    req = tmp_path / "r.txt"
    req.write_text("# c\nfastapi>=0.1\n\naudio-separator[gpu]>=0.30  # x\n", encoding="utf-8")
    assert b.requirements_for("gpu", req) == ["fastapi>=0.1", "audio-separator[gpu]>=0.30"]
    assert b.requirements_for("cpu", req) == ["fastapi>=0.1", "audio-separator[cpu]>=0.30"]


def test_real_requirements_are_ascii_and_parse():
    text = (ROOT / "requirements.txt").read_bytes()
    text.decode("ascii")  # 中国語・日本語の Windows の pip でも読めるように
    lines = b.requirements_for("cpu", ROOT / "requirements.txt")
    assert any(x.startswith("audio-separator[cpu]") for x in lines)


def test_status_file(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "DATA", tmp_path)
    monkeypatch.setattr(b, "STATUS", tmp_path / "install.json")
    b.write_status(state="installing", mode="cpu")
    b.write_status(state="ok")
    import json
    d = json.loads((tmp_path / "install.json").read_text(encoding="utf-8"))
    assert d["state"] == "ok" and d["mode"] == "cpu" and "updated" in d


def test_installer_script_lists_existing_files():
    iss = (ROOT / "installer" / "hamoru.iss").read_bytes()
    assert iss.startswith(b"\xef\xbb\xbf")  # Inno Setup が日本語を正しく読むため BOM 付き
    text = iss.decode("utf-8-sig")
    for name in ("app.py", "run.py", "requirements.txt", "LICENSE", "README.md", "web\\assets\\icon.ico"):
        assert (ROOT / name.replace("\\", "/")).exists(), name
    assert "PrivilegesRequired=lowest" in text and "hamoru.setup_ui" in text
    for img in ("wizard-art.bmp", "wizard-small.bmp", "wizard-small-200.bmp"):
        assert (ROOT / "installer" / img).exists(), img
    assert (ROOT / "web" / "setup.html").exists()


def test_runner_parses_pip_output():
    import sys
    ev = []
    r = b.Runner(ev.append)
    code = ("print('Collecting torch');print('Downloading torch-2.9.0%2Bcu126-cp311-cp311-win_amd64.whl (2.4 GB)');"
            "print('Progress 100 of 400');print('Progress 400 of 400');print('Successfully installed torch')")
    assert r._run([sys.executable, "-c", code]) == 0
    assert {"type": "download", "name": "torch", "size": "2.4 GB"} in ev
    assert {"type": "progress", "done": 400, "total": 400} in ev
    assert any(e["type"] == "log" and "Successfully" in e["line"] for e in ev)


def test_setup_ui_api(monkeypatch):
    from hamoru import setup_ui
    calls = []

    class FakeRunner:
        def __init__(self, emit, want_ai=False, repair=False):
            self.emit = emit; calls.append((want_ai, repair))
        def run(self):
            self.emit({"type": "step", "key": "check"}); self.emit({"type": "done", "ok": True}); return True

    monkeypatch.setattr(setup_ui, "Runner", FakeRunner)
    api = setup_ui.Api(["--lang", "zh", "--repair"])
    assert api.config() == {"lang": "zh", "ai": False, "update": False}
    assert api.start(True)
    import time
    for _ in range(50):
        r = api.poll(0)
        if r["finished"]:
            break
        time.sleep(0.02)
    assert r["finished"] is True and r["events"][-1]["type"] == "done" and calls == [(True, True)]


def test_installer_custom_window_texts_in_all_languages():
    text = (ROOT / "installer" / "hamoru.iss").read_text(encoding="utf-8-sig")
    import re
    keys = {m.group(2) for m in re.finditer(r"^(ja|zh|en)\.(\w+)=", text, re.M)}
    for k in keys:
        for lang in ("ja", "zh", "en"):
            assert re.search(rf"^{lang}\.{k}=", text, re.M), f"{lang}.{k}"
    for k in re.findall(r"CustomMessage\('(\w+)'\)", text):
        assert k in keys, k


def test_installer_script_has_single_bom():
    raw = (ROOT / "installer" / "hamoru.iss").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and not raw[3:].startswith(b"\xef\xbb\xbf")  # BOM が 2 重だと Inno Setup が 1 行目を読めない
