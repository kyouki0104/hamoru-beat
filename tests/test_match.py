"""v1.3：歌詞とジャケットの取り込み（ネットには出ず、httpx の偽の応答で確かめる）。"""

import json

import httpx

import pytest

from hamoru import match


@pytest.fixture(autouse=True)
def _reset_itunes_limit():
    match._itunes_calls.clear()

LRC = "[00:01.00]一行目\n[00:05.00]二行目\n"
LYR = [
    {"id": 1, "trackName": "紅蓮華", "artistName": "LiSA", "albumName": "紅蓮華", "duration": 238.0,
     "instrumental": False, "plainLyrics": "一行目", "syncedLyrics": LRC},
    {"id": 2, "trackName": "紅蓮華", "artistName": "LiSA", "albumName": "鬼滅の刃", "duration": 60.0,
     "instrumental": False, "plainLyrics": "一行目", "syncedLyrics": LRC},
    {"id": 3, "trackName": "紅蓮華", "artistName": "LiSA", "albumName": "LEO-NiNE", "duration": 330.0,
     "instrumental": False, "plainLyrics": "一行目", "syncedLyrics": LRC},
    {"id": 4, "trackName": "紅蓮華", "artistName": "別の人", "albumName": "カバー", "duration": 250.0,
     "instrumental": False, "plainLyrics": "一行目", "syncedLyrics": None},
]
IT = {"results": [{"trackName": "紅蓮華", "artistName": "LiSA", "trackTimeMillis": 238000,
                   "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/x/100x100bb.jpg"}]}


def client(lyr=LYR, it=IT):
    def handler(req: httpx.Request):
        if req.url.host == "lrclib.net" and req.url.path == "/api/search":
            return httpx.Response(200, json=lyr)
        if req.url.host == "lrclib.net" and req.url.path.startswith("/api/get/"):
            return httpx.Response(200, json={"syncedLyrics": LRC})
        if req.url.host == "itunes.apple.com":
            return httpx.Response(200, json=it)
        if req.url.host.endswith("mzstatic.com"):
            return httpx.Response(200, content=b"\xff\xd8\xff\xe0fakejpeg", headers={"content-type": "image/jpeg"})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_normalize_and_clean_title():
    assert match.normalize("紅蓮華 (TV size)") == match.normalize("紅蓮華")
    assert match.normalize("ＬｉＳＡ") == "lisa"
    assert match.clean_query_title("想你想你_full2") == "想你想你"


def test_candidates_rank_by_duration_and_attach_cover():
    cands = match.find("紅蓮華", "LiSA", 239.0, client=client())
    assert cands[0].id == "lrclib:1"  # 長さが一番近い版が先頭
    assert cands[0].cover_url.endswith("/600x600bb.jpg")  # ジャケットは 600px に
    assert "長さがほぼ同じ" in cands[0].reasons


def test_choose_follows_the_rules():
    cands = match.find("紅蓮華", "LiSA", 239.0, client=client())
    assert cands[0].exact and "完全一致" in cands[0].reasons
    # 1. 完全一致・長さも合う時間付き → そのまま
    how, c = match.choose(cands, 239.0)
    assert (how, c.id) == ("synced", "lrclib:1")
    # 2. 完全一致だが長さが合う版がない → 文字だけ借りて AI で合わせる
    how, c = match.choose(cands, 200.0)
    assert how == "align" and c.artist == "LiSA"
    # 3. アーティスト名が違う／わからない → 自動では何もしない
    assert match.choose(match.find("紅蓮華", "別の歌手", 239.0, client=client()), 239.0) is None
    assert match.choose(match.find("紅蓮華", "", 239.0, client=client()), 239.0) is None


def test_cover_url_allowlist():
    assert match.cover_url_allowed("https://is1-ssl.mzstatic.com/a/600x600bb.jpg")
    assert not match.cover_url_allowed("http://is1-ssl.mzstatic.com/a.jpg")
    assert not match.cover_url_allowed("https://evil.example.com/mzstatic.com.jpg")
    data, ext = match.fetch_cover("https://is1-ssl.mzstatic.com/a/600x600bb.jpg", client=client())
    assert ext == ".jpg"


def test_set_and_reset_cover(tmp_path, monkeypatch):
    from hamoru import library
    monkeypatch.setattr(library, "LIBRARY_DIR", tmp_path)
    src = tmp_path / "a.mp3"
    src.write_bytes(b"not really audio")
    meta = library.new_track(src, title="t")
    tid = meta["id"]
    assert not meta["has_cover"]
    m = library.set_cover(tid, b"\x89PNG\r\n\x1a\nx", ".png", source="user")
    assert m["has_cover"] and m["cover_source"] == "user" and library.cover_path(tid).suffix == ".png"
    m = library.reset_cover(tid)
    assert not m["has_cover"] and library.cover_path(tid) is None


def test_retry_with_itunes_official_name():
    """ファイル名の曲名（ローマ字など）で見つからないとき、iTunes の正式な表記で探し直す。"""
    calls = []

    def handler(req: httpx.Request):
        if req.url.host == "lrclib.net":
            calls.append(dict(req.url.params))
            name = req.url.params.get("track_name") or req.url.params.get("q", "")
            return httpx.Response(200, json=LYR[:1] if "紅蓮華" in name else [])
        if req.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": [{"trackName": "紅蓮華", "artistName": "LiSA", "trackTimeMillis": 238000,
                                                          "artworkUrl100": "https://is1-ssl.mzstatic.com/x/100x100bb.jpg"}]})
        return httpx.Response(404)

    c = httpx.Client(transport=httpx.MockTransport(handler))
    cands = match.find("gurenge", "LiSA", 238.0, client=c)
    assert cands and cands[0].title == "紅蓮華"
    assert any(p.get("track_name") == "紅蓮華" for p in calls)


def test_other_artist_is_marked_and_not_auto():
    other = [dict(LYR[0], id=21, artistName="王心凌", trackName="想你想你", duration=136.0)]
    cands = match.find("想你想你", "424", 136.0, client=client(lyr=other, it={"results": []}))
    assert "別のアーティスト" in cands[0].reasons
    assert match.choose(cands, 136.0) is None


def test_chinese_titles_use_chinese_stores():
    assert match._stores("晴天周杰伦")[0] == "tw"
    assert match._stores("紅蓮華LiSA")[0] in ("tw",)  # かなのない漢字だけの曲名は中国語圏も探す
    assert match._stores("心のツバサ")[0] == "jp"


def test_own_cover_offered_even_when_lyrics_are_other_artists():
    """歌詞は別アーティストのものしかないが、iTunes にこの曲のジャケットがある（424「想你想你」の実例）。"""
    lyr = [dict(LYR[0], id=31, trackName="想你想你", artistName="王心凌", duration=177.0)]
    it = {"results": [{"trackName": "想你想你", "artistName": "424", "trackTimeMillis": 136000,
                       "artworkUrl100": "https://is1-ssl.mzstatic.com/x/100x100bb.jpg"}]}
    cands = match.find("想你想你", "424", 135.8, client=client(lyr=lyr, it=it))
    assert match.exact_cover(cands).cover_url.endswith("600x600bb.jpg")
    assert match.choose(cands, 135.8) is None  # 歌詞は付けない


def test_itunes_cover_keeps_store_link_and_rate_limit():
    it = {"results": [dict(IT["results"][0], trackViewUrl="https://music.apple.com/jp/album/x?i=1")]}
    cands = match.find("紅蓮華", "LiSA", 239.0, client=client(it=it))
    c = match.exact_cover(cands)
    assert c.cover_source == "itunes" and match.store_url_allowed(c.store_url)
    assert not match.store_url_allowed("https://evil.example.com/")
    match._itunes_calls.clear()
    assert all(match._itunes_allowed() for _ in range(match.ITUNES_PER_MIN))
    assert not match._itunes_allowed()  # 1 分の上限を超えたら iTunes には聞かない
    match._itunes_calls.clear()


def test_cover_art_archive_fallback():
    def handler(req: httpx.Request):
        if req.url.host == "lrclib.net":
            return httpx.Response(200, json=[])
        if req.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        if req.url.host == "musicbrainz.org":
            return httpx.Response(200, json={"recordings": [{"title": "想你想你", "length": 136000,
                "artist-credit": [{"name": "424"}], "releases": [{"id": "abc-123"}]}]})
        return httpx.Response(404)
    match._itunes_calls.clear()
    cands = match.find("想你想你", "424", 135.8, client=httpx.Client(transport=httpx.MockTransport(handler)))
    c = match.exact_cover(cands)
    assert c and c.cover_source == "caa" and c.cover_url == "https://coverartarchive.org/release/abc-123/front-500"
    assert match.cover_url_allowed(c.cover_url)
