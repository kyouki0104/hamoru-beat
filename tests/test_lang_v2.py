"""新しい画面の 3 言語（web/assets/v2/lang.js・lang-dict.js・DEVLOG #119）。画面の文は中国語で書き、対照表で日本語・英語にする。"""
import json
import re
from pathlib import Path

from hamoru import config, extras, library

V2 = Path(__file__).parent.parent / "web" / "assets" / "v2"
HAN = re.compile(r"[\u3400-\u9fff]")


def _dict() -> dict[str, list[str]]:
    t = (V2 / "lang-dict.js").read_text("utf-8")
    return json.loads(re.sub(r",\s*}\s*$", "}", t[t.index("= {") + 2:t.rindex("}") + 1]))


def _literals(s: str) -> list[str]:
    """JS の文字列を取り出す。テンプレートの式の部分は \\x00 に置き換える。"""
    out: list[str] = []

    def code(i: int, inside: bool) -> int:
        prev, depth = "", 0
        while i < len(s):
            c = s[i]
            if inside and c == "}" and not depth:
                return i + 1
            depth += (c == "{") - (c == "}")
            if s.startswith("//", i) and prev != ":":
                i = s.find("\n", i)
                if i < 0:
                    return len(s)
                continue
            if s.startswith("/*", i):
                i = s.index("*/", i) + 2
                continue
            if c in "\"'":
                m = re.compile(r"((?:\\.|[^\\%s])*)%s" % (c, c), re.S).match(s, i + 1)
                out.append(m[1])
                i, prev = m.end(), '"'
                continue
            if c == "`":
                i, prev = template(i + 1), '"'
                continue
            if c == "/" and prev in "(,=:[!&|?{};>+\n":  # 正規表現
                i, prev = re.compile(r"(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\[])+/").match(s, i + 1).end(), "/"
                continue
            if not c.isspace():
                prev = c
            i += 1
        return i

    def template(i: int) -> int:
        buf = ""
        while s[i] != "`":
            if s[i] == "\\":
                buf, i = buf + s[i:i + 2], i + 2
            elif s.startswith("${", i):
                buf, i = buf + "\x00", code(i + 2, True)
            else:
                buf, i = buf + s[i], i + 1
        out.append(buf)
        return i + 1

    code(0, False)
    return out


def _texts() -> set[str]:
    keys = set()
    for f in V2.glob("*.js"):
        if f.name.startswith("lang"):
            continue
        for lit in _literals(f.read_text("utf-8")):
            t = lit.replace('\\"', '"')
            for p in re.findall(r'(?:placeholder|title|aria-label|alt)="([^"]*)"', t) + re.split(r"<[^<>]*>", re.sub(r"<style.*?</style>", "", t, flags=re.S)):
                p = re.sub(r"\s+", " ", p).strip()
                if HAN.search(p) and not re.search(r'[<>]|="', p):
                    n = iter(range(99))
                    keys.add(re.sub("\x00", lambda _: "{%d}" % next(n), p).replace("\\\\", "\\"))
    return keys


def test_every_text_on_the_new_screen_is_translated():
    d = _dict()
    assert not sorted(_texts() - set(d)), "lang-dict.js に足りない文"


def test_translations_are_complete_and_keep_placeholders():
    for k, v in _dict().items():
        assert len(v) == 2 and all(x.strip() for x in v), k
        for x in v:
            assert sorted(re.findall(r"\{\d\}", x)) == sorted(re.findall(r"\{\d\}", k)), k
        assert not HAN.search(v[1].replace("遊星", "")) or k in ("数", "窓", "日本語", "简体中文") or "歌詞”" in v[1] or "日本語" in v[1], k


def test_exported_names_follow_the_screen_language(tmp_path):
    src = tmp_path / "a.wav"
    src.write_bytes(b"x")
    t = library.new_track(src, title="Song", artist="A")["id"]
    library.stem_path(t, "inst").write_bytes(b"x")
    library.update_meta(t, stems=["inst"], options={"mode": "harmony"})
    d = _dict()
    for i, lang in ((None, "zh"), (0, "ja"), (1, "en")):
        config.save_settings({"ui_lang": lang})
        folder = Path(extras.export_stems(t, str(tmp_path / lang)))
        want = "带和声伴奏" if i is None else d["带和声伴奏"][i]
        assert [p.name for p in folder.iterdir()] == [f"Song_{want}.wav"]
        if i is not None:  # 画面の「書き出す名前」と同じ言葉
            assert [d[x][i] for x in extras.STEM_NAMES["zh"]] == list(extras.STEM_NAMES[lang])
    config.save_settings({"ui_lang": "ja"})
