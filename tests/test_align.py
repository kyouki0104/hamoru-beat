"""v1.3：AI の時間合わせの前後処理（モデルは使わない部分）。"""

from hamoru import align


def test_clean_lines_drops_tags_and_headings():
    text = "[ti:曲]\n[00:01.00]一行目\n\n[Chorus]\n二行目\n（間奏）\n三行目"
    assert align.clean_lines(text) == ["一行目", "二行目", "三行目"]


def test_language_guess():
    assert align.guess_language(["夜の窓に 星をかぞえて"]) == "ja"
    assert align.guess_language(["故事的小黄花"]) == "zh"
    assert align.guess_language(["hello world"]) == "en"


def test_to_lrc_one_segment_per_line_and_never_goes_back():
    lines = ["一行目", "二行目", "三行目"]
    segs = [{"start": 1.2, "end": 3, "text": "一行目"}, {"start": 0.5, "end": 5, "text": "二行目"}, {"start": 65.25, "end": 70, "text": "三行目"}]
    lrc = align.to_lrc(lines, segs, {"title": "t", "artist": "a"})
    body = [l for l in lrc.splitlines() if l.startswith("[0")]
    assert body == ["[00:01.20]一行目", "[00:01.20]二行目", "[01:05.25]三行目"]
    assert "[ar:a]" in lrc


def test_map_starts_when_segment_count_differs():
    lines = ["あいう", "えお", "かき"]
    segs = [{"start": 0.0, "end": 5.0, "text": "あいうえお"}, {"start": 10.0, "end": 12.0, "text": "かき"}]
    st = align.map_starts(lines, segs)
    assert st[0] == 0.0 and 2.0 < st[1] < 4.0 and st[2] == 10.0


def test_credit_lines_are_not_aligned():
    text = "作词：A\n作曲 : B\n编曲：C\n混音：D\n母带：E\nLyrics: F\n又到了一个想你的晚上\n时间：凌晨三点"
    assert align.clean_lines(text) == ["又到了一个想你的晚上", "时间：凌晨三点"]


def test_credits_kept_at_the_top_but_not_aligned():
    text = "编曲：C\n混音：D\n一行目\n二行目"
    lines, credits = align.clean_lines(text), align.credit_lines(text)
    lrc = align.to_lrc(lines, [{"start": 12.0, "end": 13, "text": "一行目"}, {"start": 15.0, "end": 16, "text": "二行目"}], None, credits)
    assert lrc.splitlines()[:4] == ["[00:00.00]编曲：C", "[00:00.01]混音：D", "[00:12.00]一行目", "[00:15.00]二行目"]


def test_unknown_credit_heading_at_the_top():
    text = "编曲：C\n封面：E\n出品人：F\n又到了一个想你的晚上\n时间：凌晨三点"
    assert align.credit_lines(text) == ["编曲：C", "封面：E", "出品人：F"]
    assert align.clean_lines(text) == ["又到了一个想你的晚上", "时间：凌晨三点"]
