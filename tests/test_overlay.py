"""v2.0：/live とデスクトップ歌詞の窓、声に合わせた 1 文字ずつの進み（DEVLOG #116）。"""
import re
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from hamoru import config, library, pitch, stage
from hamoru.server import app

client = TestClient(app)
V2 = Path(__file__).parent.parent / "web" / "assets" / "v2"


def test_voiced_joins_breaths_and_drops_clicks():
    lv = np.zeros(200)
    lv[10:50] = lv[52:80] = .3  # 80 ms の切れ目はつながる
    lv[120] = .3  # 40 ms だけの音は捨てる
    assert pitch.voiced(lv, .04) == [[.4, 3.2]]
    assert pitch.voiced(np.zeros(0), .04) == [] == pitch.voiced(np.zeros(50), .04)


def test_voice_endpoint(tmp_path):
    src = tmp_path / "a.wav"
    src.write_bytes(b"x")
    tid = library.new_track(src, title="a")["id"]
    assert client.get(f"/api/tracks/{tid}/voice").json() == {"on": []}  # 声の分けられていない曲
    t = np.arange(48000 * 4) / 48000
    x = (.3 * np.sin(2 * np.pi * 220 * t) * ((t > 1) & (t < 2.5))).astype("float32")
    sf.write(library.stem_path(tid, "lead"), x, 48000, format="FLAC")
    (a, b), = client.get(f"/api/tracks/{tid}/voice").json()["on"]
    assert abs(a - 1) < .05 and abs(b - 2.5) < .05
    assert client.get("/api/tracks/nope/voice").status_code == 404


def test_every_style_and_background_can_be_drawn():
    css, live = (V2 / "fx.css").read_text("utf-8"), (V2 / "live.js").read_text("utf-8")
    look = (V2 / "look.js").read_text("utf-8")
    names = re.findall(r'\["([a-z]+)", "[^"]+", "', live[live.index("LSG"):live.index("const base")])
    names = [n for n in names if n != "dir"]
    assert len(set(names)) == 29 and set(names) <= set(stage.STYLES)
    assert all(f".y-{n}" in css or n in ("stack",) for n in names)
    bgs = re.search(r"lbg: \{(.*?)\}", look)[1]
    assert set(re.findall(r'"(\w+)"', bgs)) == set(stage.CHOICES["bg"])


def test_page_globals_do_not_clash_with_the_window_bridge():
    # pywebview の evaluate_js は var value / var keys を使う。同じ名前の let・const があると、画面との受け渡しが止まる
    for f in V2.glob("*.js"):
        assert not re.search(r"^(?:let|const|var) (?:value|keys)\b", f.read_text("utf-8"), re.M), f.name


def test_settings_survive_a_broken_write():
    config.save_settings({"language": "zh"})
    config.SETTINGS_PATH.with_suffix(".tmp").write_text("{", encoding="utf-8")
    assert config.load_settings()["language"] == "zh"
    config.save_settings({"language": "ja"})
