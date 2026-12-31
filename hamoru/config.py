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

# AMD（DirectML）用。RoFormer は動かせないので、品質は同じ MDX-Net の重なりとノイズ除去で変える（DEVLOG #125）。
DML_MODEL_PRESETS: dict[str, dict] = {
    "low": {"vocals": "UVR-MDX-NET-Inst_HQ_4.onnx", "karaoke": "UVR_MDXNET_KARA_2.onnx", "overlap": 0.1, "denoise": False},
    "medium": {"vocals": "UVR-MDX-NET-Inst_HQ_4.onnx", "karaoke": "UVR_MDXNET_KARA_2.onnx", "overlap": 0.25, "denoise": False},
    "high": {"vocals": "UVR-MDX-NET-Inst_HQ_4.onnx", "karaoke": "UVR_MDXNET_KARA_2.onnx", "overlap": 0.5, "denoise": True},
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "ja",  # 訳詞の言語（ja / zh）
    "ui_lang": "ja",  # v1.4：画面の言語（ja / zh / en）
    "device": "auto",  # auto / dml / cpu
    "quality": "medium",
    "mode": "harmony",  # harmony（ハモリ残し）/ inst（完全インスト）/ three（3トラック）
    "theme": {"mode": "dark", "accent": "sakura"},
    "window": {"mode": "auto", "width": 1440, "height": 900},  # v1.2: 起動時のウィンドウの大きさ（auto / fixed）  # v1.2: dark / light × ice・honey・sakura・mint・coral・lavender
    "translation_model": "claude-haiku-5-5",
    "auto_match": True,
    # v1.6：再生の出力先（DEVLOG #80）。device が "" なら Windows の既定。exclusive は WASAPI の排他モード
    "audio": {"device": "", "exclusive": False, "pair": 0},  # pair：0 なら出力 1/2、1 なら 3/4（v2.0）
    # v2.1：続けて歌う（DEVLOG #94）。end は曲が終わったあとの動き（stop / next / loop / one / shuffle）
    "playback": {"end": "stop", "master": 0.85, "levels": {"lead": 1.0, "backing": 1.0, "inst": 0.85}, "muted": {}},
    # v2.2：裏で動かす（DEVLOG #95）。close は ✕ を押したとき（quit / tray / ask）
    "close": "quit",
    "shortcuts": {
        "app_on": True, "global_on": False,
        "app": {"play": "Space", "prev": "Ctrl+Left", "next": "Ctrl+Right", "desk": "D", "volup": "Ctrl+Up", "voldown": "Ctrl+Down",
                "mute": "M", "forward": "Right", "back": "Left", "lead": "V", "inst": "B", "window": ""},
        "global": {"play": "Ctrl+Alt+Space", "prev": "Ctrl+Alt+Left", "next": "Ctrl+Alt+Right", "desk": "Ctrl+Alt+D",
                   "volup": "Ctrl+Alt+Up", "voldown": "Ctrl+Alt+Down", "mute": "", "forward": "", "back": "",
                   "lead": "Ctrl+Alt+V", "inst": "", "window": "Ctrl+Alt+H"},
    },
    "desk": {"on": False, "locked": False, "size": 32, "color": "#ff9ec4", "layout": "double", "align": "center",
             "font": "yahei", "bg": 40, "x": None, "y": None,
             "fx": {}},  # fx：排版ごとの細かい動き（v2.0 の画面が決める）
    "remote": {"on": False, "volume": True},  # v2.5：スマホのリモコン（DEVLOG #98）。オンの間だけ LAN に開く
    # v2.4：録音（DEVLOG #97）。offset_ms は音の遅れの補正（自動の調整か手動）、levels は耳に返す音量で、録れる音には影響しない
    "record": {"device": "", "channel": "1", "countdown": True, "offset_ms": 0, "monitor": 0.0,
               "levels": {"inst": 1.0, "backing": 0.6, "lead": 0.0}},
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
        # v2.3：背景・書体・位置・動き（DEVLOG #96）。pos が "" なら向きに合わせた今までの位置
        "bg": "none", "font": "", "pos": "", "align": "center", "speed": 100, "glow": 100, "x": 0, "y": 0, "zoom": 1,
        "show_next": True,  # v2.0
    },
    "live_presets": {},
}

_lock = threading.RLock()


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
            with _lock:  # 書いている途中の半端なファイルを読まない（初期設定に戻ったように見えていた）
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
        tmp = SETTINGS_PATH.with_suffix(".tmp")  # 途中で電源が落ちても、前の設定が残る
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS_PATH)
        return merged
