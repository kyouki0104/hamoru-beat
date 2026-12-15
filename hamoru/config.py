"""アプリ全体の設定と保存先パス。

ユーザーデータはすべてローカル（既定ではプロジェクト直下の data/）に保存し、外部へは送信しない。
例外は、ユーザーが自分で API キーを設定したときの歌詞翻訳のみ。
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
DATA_DIR = Path(os.environ.get("HAMORU_HOME", PROJECT_ROOT / "data"))
LIBRARY_DIR = DATA_DIR / "library"
MODELS_DIR = DATA_DIR / "models"
UPLOAD_DIR = DATA_DIR / "uploads"
SETTINGS_PATH = DATA_DIR / "settings.json"
LOG_DIR = DATA_DIR / "logs"

# v1.5：インストーラーで入れた版か（Python がアプリのフォルダの中にある）。案内の文を切り替えるのに使う
INSTALLED = (PROJECT_ROOT / "python" / "python.exe").exists()
AI_PARTS_HINT = ("スタートメニューの「Hamoru Beat Tools」→「AI で歌詞の時間を合わせる部品を入れる」を一度実行してください" if INSTALLED
                 else "Hamoru Beat フォルダの install-ai-lyrics.bat を一度実行してください")
FURIGANA_HINT = ("スタートメニューの「Hamoru Beat Tools」→「Hamoru Beat の修復」を一度実行してください" if INSTALLED
                 else "Hamoru Beat フォルダの install-furigana.bat を一度実行してください")

MAX_DURATION_SEC = 10 * 60  # 1曲あたり最大10分
SUPPORTED_EXT = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".aiff", ".aif"}

# 分離モデルのプリセット。モデル名は audio-separator のモデル一覧に準拠。
# 品質ごとに「ボーカル分離用」と「カラオケ（メイン/ハモリ分離）用」を持つ。
#
# GPU（NVIDIA）用は PyTorch で動く RoFormer モデルを使う。ONNX のモデルは onnxruntime と
# CUDA の版が合わないと、GPU があっても黙って CPU で動いてしまうため（DEVLOG #13）。
# CPU 用は、CPU でも比較的速い ONNX（MDX-Net）モデルを使う。
MODEL_PRESETS: dict[str, dict[str, str]] = {
    "low": {
        "label": "低（速い）",
        "vocals": "UVR-MDX-NET-Inst_HQ_3.onnx",
        "karaoke": "UVR_MDXNET_KARA_2.onnx",
    },
    "medium": {
        "label": "中（おすすめ）",
        "vocals": "UVR-MDX-NET-Inst_HQ_4.onnx",
        "karaoke": "UVR_MDXNET_KARA_2.onnx",
    },
    "high": {
        "label": "高（高音質・遅い）",
        "vocals": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "karaoke": "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
    },
}

# overlap は「窓を何回重ねて計算するか」。大きいほどつなぎ目がなめらかだが、時間はほぼ比例して増える。
# v1.0.1 の 4 / 8 では GPU でも CPU と同じくらい遅かったため、v1.1 で 2 / 4 に下げた（DEVLOG #13）。
GPU_MODEL_PRESETS: dict[str, dict] = {
    "low": {
        "vocals": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "karaoke": "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
        "overlap": 2,
    },
    "medium": {
        "vocals": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "karaoke": "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
        "overlap": 2,
    },
    "high": {
        "vocals": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "karaoke": "mel_band_roformer_karaoke_becruily.ckpt",
        "overlap": 4,
    },
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "ja",  # 訳詞の言語（ja / zh）
    "ui_lang": "ja",  # v1.4：画面の言語（ja / zh / en）
    "device": "auto",  # auto / cuda / cpu
    "quality": "medium",
    "mode": "harmony",  # harmony（ハモリ残し）/ inst（完全インスト）/ three（3トラック）
    "theme": {"mode": "dark", "accent": "sakura"},
    "window": {"mode": "auto", "width": 1440, "height": 900},  # v1.2: 起動時のウィンドウの大きさ（auto / fixed）  # v1.2: dark / light × ice・honey・sakura・mint・coral・lavender
    "translation_model": "claude-haiku-5-5",
    "auto_match": True,
    # v1.6：再生の出力先（DEVLOG #80）。device が "" なら Windows の既定。exclusive は WASAPI の排他モード
    "audio": {"device": "", "exclusive": False},
    "update_check": True,  # v1.5：起動時に新しい版を調べる（GitHub に問い合わせるだけ）
    "skip_version": "",  # v1.5：「この版は知らせない」にした版  # v1.3：分離後に曲名で歌詞とジャケットを探す（送るのは曲名・アーティスト名だけ）
    "live": {
        "style": "neon",
        "orientation": "horizontal",
        "font_size": 54,
        "primary": "#e8f4ff",
        "accent": "#7cc8ff",
        "show_translation": True,
        "show_title": True,
    },
    "live_presets": {},
}

_lock = threading.Lock()


def ensure_dirs() -> None:
    for d in (DATA_DIR, LIBRARY_DIR, MODELS_DIR, UPLOAD_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict[str, Any]:
    ensure_dirs()
    if SETTINGS_PATH.exists():
        try:
            saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            return _merge(DEFAULT_SETTINGS, saved)
        except (json.JSONDecodeError, OSError):
            pass
    return json.loads(json.dumps(DEFAULT_SETTINGS))


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    if "ui_lang" in patch and patch["ui_lang"] not in ("ja", "zh", "en"):
        patch = {k: v for k, v in patch.items() if k != "ui_lang"}
    with _lock:
        merged = _merge(load_settings(), patch)
        SETTINGS_PATH.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        return merged
