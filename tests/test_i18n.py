"""v1.4：画面の翻訳表（web/assets/i18n-dict.js）の形を確かめる。"""
import json
import re
from pathlib import Path

DICT = Path(__file__).resolve().parents[1] / "web" / "assets" / "i18n-dict.js"


def _entries():
    text = DICT.read_text(encoding="utf-8")
    body = text[text.index("= {") + 2: text.rindex("}") + 1]
    body = re.sub(r"^\s*//.*$", "", body, flags=re.M)  # コメントを除く
    body = re.sub(r",\s*}", "}", body)
    return json.loads(body)


def test_every_entry_has_zh_and_en():
    for key, val in _entries().items():
        assert isinstance(val, list) and len(val) == 2, key
        assert val[0].strip() or key in ("を使う",), key


def test_placeholders_match():
    for key, (zh, en) in _entries().items():
        want = sorted(re.findall(r"\{\d\}", key))
        assert sorted(re.findall(r"\{\d\}", zh)) == want, key
        assert sorted(re.findall(r"\{\d\}", en)) == want, key


def test_ui_lang_setting_rejects_unknown(tmp_path, monkeypatch):
    from hamoru import config
    monkeypatch.setattr(config, "SETTINGS_PATH", tmp_path / "settings.json")
    assert config.save_settings({"ui_lang": "en"})["ui_lang"] == "en"
    assert config.save_settings({"ui_lang": "fr"})["ui_lang"] == "en"
