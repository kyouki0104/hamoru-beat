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
    assert "PrivilegesRequired=lowest" in text and "hamoru.bootstrap" in text
