"""曲名・アーティスト名から、時間付き歌詞とジャケットを探す（v1.3・DEVLOG #48）。

送るのは曲名・アーティスト名だけ。音声はパソコンの外に出さない。
使うのは、だれでも使ってよいと公開されている API だけ：
  歌詞      LRCLIB          https://lrclib.net/docs
  ジャケット iTunes Search API（Apple）

ネットにつながらない・見つからないときは、空の結果を返すだけで、分離そのものは止めない。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from urllib.parse import urlparse

import httpx

from . import __version__

LRCLIB = "https://lrclib.net/api"
ITUNES = "https://itunes.apple.com/search"
UA = f"HamoruBeat/{__version__} (https://github.com/kyouki0104/hamoru-beat)"
TIMEOUT = 8.0
# ジャケットを取りに行ってよい場所（候補の URL をそのまま信じない）
COVER_HOSTS = ("mzstatic.com", "coverartarchive.org")
STORE_HOSTS = ("music.apple.com", "itunes.apple.com", "geo.music.apple.com")
MUSICBRAINZ = "https://musicbrainz.org/ws/2"
CAA = "https://coverartarchive.org"
# Apple の決まり：Search API はおよそ 1 分に 20 回まで（DEVLOG #62）
ITUNES_PER_MIN = 18
_itunes_calls: list[float] = []
MAX_COVER_BYTES = 8 * 1024 * 1024
# 自動で付けてよい長さの差（秒）
AUTO_DURATION_TOLERANCE = 3.0


@dataclass
class Candidate:
    id: str  # "lrclib:123"
    source: str  # 表示用 "LRCLIB"
    title: str
    artist: str
    album: str = ""
    duration: float | None = None
    synced: bool = False  # 時間付き歌詞があるか
    preview: str = ""  # 歌詞の最初の1行
    cover_url: str = ""  # ジャケット（見つかったときだけ）
    store_url: str = ""  # iTunes のジャケットのときは、その曲のストアのページ（Apple の決まりで、ジャケットの近くに置く）
    cover_source: str = ""  # "itunes" / "caa"
    score: float = 0.0
    duration_diff: float | None = None
    exact: bool = False  # 曲名とアーティスト名が完全に一致（表記ゆれ・かっこ書きは無視）
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------- 文字のそろえ ----------
_BRACKETS = re.compile(r"[\(\[（【].*?[\)\]）】]")
_NOISE = re.compile(r"(?i)\b(official|music video|mv|audio|full|ver\.?|version|tv ?size|demo|_?full\d*)\b")


def normalize(s: str) -> str:
    """表記ゆれをそろえる（全角半角・大文字小文字・かっこ書き・記号）。"""
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = _BRACKETS.sub(" ", s)
    s = s.replace("_", " ")
    s = _NOISE.sub(" ", s)
    s = re.sub(r"[\s\-‐―~〜・,.!?！？、。'\"]+", "", s)
    return s


def similarity(a: str, b: str) -> float:
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.85
    return SequenceMatcher(None, a, b).ratio()


def clean_query_title(title: str) -> str:
    """ファイル名由来の「_full2」などを外して検索しやすくする。"""
    t = re.sub(r"(?i)[_\s-]*(full|demo|inst|off ?vocal|karaoke)\d*$", "", title or "").strip()
    return t or (title or "")


# ---------- 取得 ----------
def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)


def search_lyrics(title: str, artist: str = "", client: httpx.Client | None = None) -> list[dict]:
    """LRCLIB を何通りかの聞き方で探し、重ならないようにまとめる。

    1. 曲名＋アーティスト（いちばん正確）
    2. 「曲名 アーティスト」の全文検索（表記ゆれ・並び違いに強い）
    3. 曲名だけ（アーティスト名の書き方違い・未入力のとき）
    """
    own = client is None
    c = client or _client()
    rows: list[dict] = []
    seen: set = set()

    def add(params: dict) -> None:
        r = c.get(f"{LRCLIB}/search", params=params)
        r.raise_for_status()
        data = r.json()
        for row in data if isinstance(data, list) else []:
            if row.get("id") not in seen:
                seen.add(row.get("id"))
                rows.append(row)

    try:
        if artist:
            add({"track_name": title, "artist_name": artist})
            if len(rows) < 5:
                add({"q": f"{title} {artist}"})
        if len(rows) < 5:
            add({"track_name": title})
        return rows
    finally:
        if own:
            c.close()


def search_covers(title: str, artist: str = "", client: httpx.Client | None = None) -> list[dict]:
    term = f"{title} {artist}".strip()
    own = client is None
    c = client or _client()
    try:
        out: list[dict] = []
        for country in _stores(f"{title}{artist}"):
            if not _itunes_allowed():
                break
            r = c.get(ITUNES, params={"term": term, "country": country, "entity": "song", "limit": 10})
            r.raise_for_status()
            out += r.json().get("results", [])
            # 曲名の近い結果が出たらそこで止める（出なければ次の国のストアへ）
            if any(similarity(title, x.get("trackName", "")) >= 0.75 for x in out):
                break
        return out
    finally:
        if own:
            c.close()


def _itunes_allowed() -> bool:
    """1 分あたりの回数を超えそうなら iTunes には聞かない（そのときは MusicBrainz だけで探す）。"""
    import time

    now = time.monotonic()
    while _itunes_calls and now - _itunes_calls[0] > 60:
        _itunes_calls.pop(0)
    if len(_itunes_calls) >= ITUNES_PER_MIN:
        return False
    _itunes_calls.append(now)
    return True


def store_url_allowed(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    return u.scheme == "https" and (u.hostname or "").lower() in STORE_HOSTS


def search_caa(title: str, artist: str, client: httpx.Client) -> list[dict]:
    """MusicBrainz で曲を探し、Cover Art Archive にジャケットがある版を返す（iTunes で見つからないときの予備）。

    MusicBrainz の決まり：1 秒に 1 回まで・アプリ名入りの User-Agent。ここでは 1 回だけ聞く。
    """
    if not artist:
        return []
    q = f'recording:"{title}" AND artist:"{artist}"'
    r = client.get(f"{MUSICBRAINZ}/recording", params={"query": q, "fmt": "json", "limit": 10})
    r.raise_for_status()
    out = []
    for rec in r.json().get("recordings", []):
        a = "".join((x.get("name") or "") + (x.get("joinphrase") or "") for x in rec.get("artist-credit", []))
        for rel in rec.get("releases", [])[:3]:
            if rel.get("id"):
                out.append({"title": rec.get("title") or "", "artist": a, "duration": (rec.get("length") or 0) / 1000 or None,
                            "url": f"{CAA}/release/{rel['id']}/front-500", "store": "", "source": "caa"})
    return out


def _stores(text: str) -> tuple[str, ...]:
    """iTunes のどの国のストアから探すか。中国語の曲は日本のストアにないことが多い（DEVLOG #55）。"""
    has_kana = bool(re.search(r"[\u3040-\u30ff]", text))
    has_han = bool(re.search(r"[\u4e00-\u9fff]", text))
    if has_han and not has_kana:
        return ("tw", "hk", "cn", "jp")
    return ("jp", "us")


def big_artwork(url: str) -> str:
    """iTunes の 100px のジャケット URL を 600px に。"""
    return re.sub(r"/\d+x\d+bb\.", "/600x600bb.", url or "")


def _first_line(text: str | None) -> str:
    for line in (text or "").splitlines():
        line = re.sub(r"\[[^\]]*\]", "", line).strip()
        if line:
            return line[:60]
    return ""


# ---------- 候補づくり ----------
def _cover_row(c: dict) -> dict:
    if c.get("source") == "caa":
        return c
    return {"title": c.get("trackName") or "", "artist": c.get("artistName") or "",
            "duration": (c.get("trackTimeMillis") or 0) / 1000 or None,
            "url": big_artwork(c.get("artworkUrl100") or ""),
            "store": c.get("trackViewUrl") or c.get("collectionViewUrl") or "", "source": "itunes"}


def build_candidates(title: str, artist: str, duration: float | None,
                     lyric_rows: list[dict], cover_rows: list[dict]) -> list[Candidate]:
    covers = [_cover_row(c) for c in cover_rows]

    def best_cover(t: str, a: str, d: float | None) -> dict | None:
        """曲名・アーティスト名が完全に一致するジャケットだけ（DEVLOG #56）。iTunes を優先し、長さが近いものを先に。"""
        ok = [c for c in covers if c["url"] and is_exact(t, a, c["title"], c["artist"])]
        if not ok:
            return None
        ok.sort(key=lambda c: (c["source"] != "itunes", abs((c["duration"] or 0) - d) if d and c["duration"] else 999))
        return ok[0]

    def put(cand: Candidate, cov: dict | None) -> None:
        if cov:
            cand.cover_url, cand.store_url, cand.cover_source = cov["url"], cov.get("store", ""), cov["source"]

    def label(cov: dict) -> str:
        return "iTunes" if cov["source"] == "itunes" else "Cover Art Archive"

    out: list[Candidate] = []
    seen = set()
    for row in lyric_rows:
        if row.get("instrumental"):
            continue
        synced = bool(row.get("syncedLyrics"))
        if not synced and not row.get("plainLyrics"):
            continue
        cand = Candidate(
            id=f"lrclib:{row.get('id')}", source="LRCLIB",
            title=row.get("trackName") or "", artist=row.get("artistName") or "",
            album=row.get("albumName") or "", duration=row.get("duration"),
            synced=synced, preview=_first_line(row.get("syncedLyrics") or row.get("plainLyrics")),
        )
        key = (normalize(cand.title), normalize(cand.artist), round(cand.duration or 0), cand.synced)
        if key in seen:
            continue
        seen.add(key)
        put(cand, best_cover(cand.title, cand.artist, cand.duration))
        _score(cand, title, artist, duration)
        out.append(cand)
    # この曲そのもの（曲名・アーティスト完全一致）のジャケット。歌詞の候補に付いていなければ「ジャケットだけ」の候補として出す（DEVLOG #60）
    own = best_cover(title, artist, duration)
    if own and not any(c.cover_url == own["url"] for c in out):
        cand = Candidate(id=f"cover:{own['url']}", source=label(own), title=own["title"] or title,
                         artist=own["artist"] or artist, duration=own["duration"])
        put(cand, own)
        _score(cand, title, artist, duration)
        out.append(cand)
    # 歌詞もこの曲のジャケットも見つからないとき、曲名が近いジャケットだけの候補を出す
    if not out:
        for c in covers[:6]:
            if not c["url"] or similarity(title, c["title"]) < 0.6:
                continue
            cand = Candidate(id=f"cover:{c['url']}", source=label(c), title=c["title"], artist=c["artist"], duration=c["duration"])
            put(cand, c)
            _score(cand, title, artist, duration)
            out.append(cand)
    out.sort(key=lambda c: c.score, reverse=True)
    return out


def is_exact(title: str, artist: str, c_title: str, c_artist: str) -> bool:
    return bool(artist) and normalize(title) == normalize(c_title) and normalize(artist) == normalize(c_artist)


def _score(c: Candidate, title: str, artist: str, duration: float | None) -> None:
    c.exact = is_exact(title, artist, c.title, c.artist)
    ts = similarity(title, c.title)
    s = ts * 0.55
    if artist:
        a_sim = similarity(artist, c.artist)
        s += a_sim * 0.25
        if a_sim < 0.5:
            s -= 0.15
            c.reasons.append("別のアーティスト")
    else:
        s += 0.1
    if duration and c.duration:
        c.duration_diff = round(abs(duration - c.duration), 1)
        if c.duration_diff <= AUTO_DURATION_TOLERANCE:
            s += 0.2
            c.reasons.append("長さがほぼ同じ")
        elif c.duration_diff <= 10:
            s += 0.1
    if c.synced:
        s += 0.05
        c.reasons.append("時間付き")
    if ts >= 0.99:
        c.reasons.insert(0, "曲名が一致")
    if c.exact:
        s += 0.3
        c.reasons.insert(0, "完全一致")
    c.score = round(s, 3)


def exact_cover(cands: list[Candidate]) -> Candidate | None:
    """曲名・アーティスト完全一致のジャケットを持つ候補（なければ None）。"""
    for c in cands:
        if c.exact and c.cover_url:
            return c
    return None


def choose(cands: list[Candidate], duration: float | None) -> tuple[str, Candidate] | None:
    """作者の決めた順番（DEVLOG #56）：
    1. 曲名・アーティスト名が完全一致し、長さも合う「時間付き歌詞」→ そのまま使う（"synced"）
    2. 完全一致の歌詞はあるが時間がない／長さが違う版しかない → その歌詞の文字だけを使い、AI で時間を合わせる（"align"）
    3. 完全一致がない → 自動では何もしない（None）
    """
    exact = [c for c in cands if c.exact and c.id.startswith("lrclib:")]
    if not exact:
        return None
    if duration:
        synced = [c for c in exact if c.synced and c.duration and abs(c.duration - duration) <= AUTO_DURATION_TOLERANCE]
        if synced:
            return "synced", min(synced, key=lambda c: abs(c.duration - duration))
    # 長さの近い順に、時間付き（行の区切りが正確なことが多い）を優先して文字を借りる
    exact.sort(key=lambda c: (abs((c.duration or 0) - (duration or 0)) if duration else 0, not c.synced))
    return "align", exact[0]


def find(title: str, artist: str = "", duration: float | None = None,
         client: httpx.Client | None = None) -> list[Candidate]:
    q = clean_query_title(title)
    own = client is None
    c = client or _client()
    try:
        try:
            lyr = search_lyrics(q, artist, c)
        except (httpx.HTTPError, ValueError):
            lyr = []
        try:
            cov = search_covers(q, artist, c)
        except (httpx.HTTPError, ValueError):
            cov = []
        # ファイル名の曲名では歌詞が見つからないとき、iTunes が返した正式な曲名・アーティスト名でもう一度
        if not any(r.get("syncedLyrics") for r in lyr) and cov:
            for alt in _alt_names(q, artist, cov):
                try:
                    lyr += [r for r in search_lyrics(alt[0], alt[1], c) if r.get("id") not in {x.get("id") for x in lyr}]
                except (httpx.HTTPError, ValueError):
                    break
                if any(r.get("syncedLyrics") for r in lyr):
                    break
        # iTunes に完全一致のジャケットがなければ、MusicBrainz / Cover Art Archive でも探す（DEVLOG #62）
        if artist and not any(is_exact(q, artist, x.get("trackName", ""), x.get("artistName", "")) for x in cov):
            try:
                cov = cov + search_caa(q, artist, c)
            except (httpx.HTTPError, ValueError):
                pass
        return build_candidates(q, artist, duration, lyr, cov)
    finally:
        if own:
            c.close()


def _alt_names(title: str, artist: str, cover_rows: list[dict]) -> list[tuple[str, str]]:
    """iTunes の結果から、曲名が近いものの正式な表記を最大 2 つ。"""
    out: list[tuple[str, str]] = []
    for c in cover_rows:
        t, a = c.get("trackName") or "", c.get("artistName") or ""
        # 曲名が似ている、またはアーティストが一致する（ローマ字の曲名⇔漢字の正式名など）。何も手がかりがなければ先頭だけ
        if (similarity(title, t) >= 0.6 and (not artist or similarity(artist, a) >= 0.5)) \
                or (artist and similarity(artist, a) >= 0.8) or (not artist and not out):
            pair = (re.sub(r"\s*[\(（].*?[\)）]\s*", " ", t).strip(), a)
            if pair not in out and normalize(pair[0]) + normalize(pair[1]) != normalize(title) + normalize(artist):
                out.append(pair)
        if len(out) >= 2:
            break
    return out


def fetch_lyrics(candidate_id: str, client: httpx.Client | None = None) -> str:
    """候補の ID から LRC を取る。時間付きがなければ時間なしの文章を返す。"""
    if not candidate_id.startswith("lrclib:"):
        return ""
    num = candidate_id.split(":", 1)[1]
    if not num.isdigit():
        raise ValueError("invalid id")
    own = client is None
    c = client or _client()
    try:
        r = c.get(f"{LRCLIB}/get/{num}")
        r.raise_for_status()
        row = r.json()
        return row.get("syncedLyrics") or row.get("plainLyrics") or ""
    finally:
        if own:
            c.close()


def cover_url_allowed(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in COVER_HOSTS)


def fetch_cover(url: str, client: httpx.Client | None = None) -> tuple[bytes, str]:
    if not cover_url_allowed(url):
        raise ValueError("このジャケットの URL は使えません")
    own = client is None
    c = client or _client()
    try:
        r = c.get(url)
        r.raise_for_status()
        data = r.content
        ctype = r.headers.get("content-type", "")
        if len(data) > MAX_COVER_BYTES:
            raise ValueError("ジャケット画像が大きすぎます")
        if data[:3] == b"\xff\xd8\xff":
            return data, ".jpg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return data, ".png"
        raise ValueError(f"画像ではありません（{ctype}）")
    finally:
        if own:
            c.close()


def image_ext(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None
