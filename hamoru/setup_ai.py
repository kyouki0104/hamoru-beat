"""「AI で歌詞の時間を合わせる」部品を入れる（v1.3・DEVLOG #57 #59）。install-ai-lyrics.bat から呼ばれる。

いまの PyTorch（GPU 版）を入れ替えてしまわないように、openai-whisper と stable-ts は
依存なし（--no-deps）で入れ、torch 以外の依存（tiktoken など）だけを足す。
stable-ts が求める torchaudio は PyTorch 2.12 以降向けが配布されていないので、
使う部分だけを hamoru/_torchaudio_shim.py で代わりに用意する。
最後に音声認識モデル（small、約 460MB）を先に取ってくる。
"""

from __future__ import annotations

import subprocess
import sys

STABLE_TS = "stable-ts==2.19.1"
WHISPER = "openai-whisper==20250625"


def pip(*args: str) -> None:
    print(">", "pip", " ".join(args), flush=True)
    subprocess.check_call([sys.executable, "-m", "pip", *args])


def main() -> int:
    try:
        import torch
    except ImportError:
        print("PyTorch が入っていません。先に README の手順で入れてください。")
        return 1
    ver = torch.__version__
    print(f"PyTorch {ver}（{'GPU: ' + torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'}）")
    # torch に触れないよう、Whisper と stable-ts は依存なしで入れ、torch 以外の依存だけを足す
    pip("install", "--no-deps", WHISPER, STABLE_TS)
    pip("install", "more-itertools", "tiktoken", "tqdm", "numba")

    from hamoru._torchaudio_shim import install as shim

    if shim():
        print("torchaudio の代わりを使います（PyTorch のこの版向けの torchaudio は配布されていないため）")
    import stable_whisper

    from hamoru.config import MODELS_DIR

    root = MODELS_DIR / "whisper"
    root.mkdir(parents=True, exist_ok=True)
    print("音声認識モデル（small）を準備しています。初回は数分かかります…", flush=True)
    stable_whisper.load_model("small", device="cpu", download_root=str(root))
    print("\n完了しました。Hamoru Beat を開き直すと「AI で時間を合わせる」が使えます。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
