import numpy as np

from hamoru import lyrics as lrc
from hamoru.analysis import MAJOR_PROFILE, MINOR_PROFILE, build_result, estimate_key_from_chroma
from hamoru.translate import parse_array


def test_parse_bilingual_lrc():
    text = "[ti:テスト]\n[offset:+500]\n[00:01.00]作词 : Capper\n[00:12.50]Emm racks on racks\n[00:12.50]钱堆着钱\n[00:15]Goal"
    ly = lrc.parse_lrc(text)
    assert ly.meta["ti"] == "テスト"
    assert ly.offset == 0.5
    assert [l.time for l in ly.lines] == [1.0, 12.5, 15.0]
    assert ly.lines[1].translation == "钱堆着钱"


def test_repeated_timestamps_and_index():
    ly = lrc.parse_lrc("[00:05.00][00:20.00]サビ\n[00:10.00]Aメロ")
    assert [l.text for l in ly.lines] == ["サビ", "Aメロ", "サビ"]
    assert lrc.line_index_at(ly, 4.9) == -1
    assert lrc.line_index_at(ly, 11) == 1
    assert lrc.line_index_at(ly, 9.6, user_offset=0.5) == 1


def test_attach_translation_skips_empty_lines():
    ly = lrc.parse_lrc("[00:01]a\n[00:02]\n[00:03]b")
    lrc.attach_translation(ly, ["あ", "い"])
    assert [l.translation for l in ly.lines] == ["あ", "", "い"]


def test_key_profiles_recover_known_keys():
    # F minor のプロファイルそのものを入れると F minor（またはその平行調ではない別解）にならないこと
    tonic, mode, _, scores = estimate_key_from_chroma(np.roll(MINOR_PROFILE, 5))
    assert (tonic, mode) == (5, "minor")
    r = build_result(tonic, mode, scores)
    assert r.label == "F minor" and r.label_ja == "ヘ短調" and r.relative == "Ab major"
    tonic, mode, _, _ = estimate_key_from_chroma(np.roll(MAJOR_PROFILE, 7))
    assert (tonic, mode) == (7, "major")


def test_parse_translation_array_pads_and_trims():
    assert parse_array('```json\n["a","b"]\n```', 3) == ["a", "b", ""]
    assert parse_array('["a","b","c"]', 2) == ["a", "b"]


def test_requirements_is_ascii_only():
    # 中国語・日本語版 Windows の pip は requirements.txt を GBK/CP932 で読むため（DEVLOG #10）
    from pathlib import Path

    Path(__file__).resolve().parent.parent.joinpath("requirements.txt").read_bytes().decode("ascii")
