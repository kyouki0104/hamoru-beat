"""歌詞の翻訳（日本語 / 中国語）。

Claude API を使う。API キーは環境変数 ANTHROPIC_API_KEY か、設定画面で入力したもの
（data/settings.json に保存。data/ は Git に含めない）を使う。
キーがない場合は、訳詞を手で貼り付けることもできる。
1曲につき1回だけ翻訳し、結果は曲フォルダにキャッシュする。
"""

from __future__ import annotations

import json
import os
import re

import httpx

LANG_NAMES = {"ja": "Japanese", "zh": "Simplified Chinese"}

SYSTEM_PROMPT = (
    "You translate song lyrics for live-stream subtitles. "
    "Keep the meaning, mood and slang natural for native listeners, keep each line short, "
    "and never merge or split lines. Proper nouns and English words that are part of the hook may stay as is. "
    "Return ONLY a JSON array of strings with exactly the same number of items as the input."
)


class TranslationError(RuntimeError):
    pass


def api_key(settings: dict) -> str | None:
    return os.environ.get("ANTHROPIC_API_KEY") or settings.get("anthropic_api_key") or None


def translate_lines(lines: list[str], lang: str, key: str, model: str, timeout: float = 90.0) -> list[str]:
    if lang not in LANG_NAMES:
        raise TranslationError(f"未対応の言語です: {lang}")
    if not lines:
        return []
    user = (
        f"Translate each line into {LANG_NAMES[lang]}. "
        f"Input ({len(lines)} lines) as JSON:\n{json.dumps(lines, ensure_ascii=False)}"
    )
    try:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 4096,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=timeout,
        )
    except httpx.HTTPError as e:
        raise TranslationError(f"翻訳サーバーに接続できませんでした: {e}") from e
    if r.status_code != 200:
        raise TranslationError(f"翻訳に失敗しました（HTTP {r.status_code}）: {r.text[:200]}")
    text = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    return parse_array(text, len(lines))


def parse_array(text: str, expected: int) -> list[str]:
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        raise TranslationError("翻訳結果の形式が正しくありません")
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise TranslationError("翻訳結果を読み取れませんでした") from e
    arr = [str(x) for x in arr]
    # 行数がずれた場合は足りない分を空にし、多い分は切り捨てて、表示のずれを防ぐ
    if len(arr) < expected:
        arr += [""] * (expected - len(arr))
    return arr[:expected]
