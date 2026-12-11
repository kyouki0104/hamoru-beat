"""v1.3：歌単。"""

import pytest

from hamoru import playlists


def test_playlist_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(playlists, "PATH", tmp_path / "playlists.json")
    p = playlists.create("配信用")
    with pytest.raises(ValueError):
        playlists.create("配信用")  # 同じ名前は作れない
    with pytest.raises(ValueError):
        playlists.create("   ")
    playlists.edit_tracks(p["id"], add=["a", "b", "a"])
    assert playlists.list_all()[0]["tracks"] == ["a", "b"]
    assert playlists.list_all({"b"})[0]["tracks"] == ["b"]  # 削除された曲は返さない
    playlists.rename(p["id"], "練習")
    playlists.remove_track_everywhere("b")
    assert playlists.list_all()[0] == {**playlists.list_all()[0], "name": "練習", "tracks": ["a"]}
    playlists.delete(p["id"])
    assert playlists.list_all() == []
