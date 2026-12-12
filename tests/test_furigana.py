"""v1.4：ふりがな（hamoru/furigana.py）。"""
import pytest

from hamoru import furigana as f


def test_to_hira_and_kanji():
    assert f.to_hira("ウタ") == "うた"
    assert f.has_kanji("夜の窓") and not f.has_kanji("ひらがなとABC")


def test_split_okurigana():
    assert f.split_okurigana("歌う", "ウタウ") == [["歌", "うた"], ["う", None]]
    assert f.split_okurigana("取り出す", "トリダス") == [["取", "と"], ["り", None], ["出", "だ"], ["す", None]]
    assert f.split_okurigana("運命", "ウンメイ") == [["運命", "うんめい"]]


needs = pytest.mark.skipif(not f.available(), reason="fugashi が入っていない")


@needs
def test_ruby_line_and_override():
    assert f.ruby("夜の窓") == [["夜", "よる"], ["の", None], ["窓", "まど"]]
    assert f.ruby("運命の人", {"運命": "さだめ"})[0] == ["運命", "さだめ"]
    assert f.ruby("I love 東京")[0] == ["I love ", None]
    assert f.ruby("ひらがなだけ") == [["ひらがなだけ", None]]


@needs
def test_words_lists_kanji_once():
    w = f.words(["運命の人", "運命の夜"], {"運命": "さだめ"})
    names = [x["word"] for x in w]
    assert names.count("運命") == 1 and w[0]["reading"] == "さだめ"


def test_save_overrides(tmp_path, monkeypatch):
    monkeypatch.setattr(f.library, "track_dir", lambda tid: tmp_path)
    got = f.save_overrides("x", {"本気": "マジ", "かな": "x", "": "a"})
    assert got == {"本気": "まじ"} and f.load_overrides("x") == {"本気": "まじ"}

