"""Hamoru（ハモる）— 歌い手・配信者のための AI 伴奏ワークステーション."""

__version__ = "1.5.0"

# Windows で分離中などに黒い cmd の窓が出ないようにする（DEVLOG #69）
from . import _nowindow as _nw

_nw.install()
