"""torchaudio の代わり（v1.3・DEVLOG #59）。

PyTorch 2.12 以降に合う torchaudio が配布されていないため、stable-ts が使う
ごく一部（resample と 2 つのフィルター）だけを、すでに入っている soxr・scipy で用意する。
Hamoru は 16kHz の音声を渡すので、ふだんは resample すら呼ばれない。
"""

from __future__ import annotations

import sys
import types


def _to_np(x):
    import torch

    return x.detach().cpu().numpy() if isinstance(x, torch.Tensor) else x


def resample(waveform, orig_freq, new_freq, **_kw):
    import numpy as np
    import soxr
    import torch

    if orig_freq == new_freq:
        return waveform
    a = _to_np(waveform).astype(np.float32)
    if a.ndim == 1:
        out = soxr.resample(a, orig_freq, new_freq)
    else:
        out = np.stack([soxr.resample(ch, orig_freq, new_freq) for ch in a.reshape(-1, a.shape[-1])]).reshape(*a.shape[:-1], -1)
    return torch.from_numpy(np.ascontiguousarray(out))


def _biquad(kind, waveform, sample_rate, cutoff_freq, Q=0.707):
    import numpy as np
    import torch
    from scipy.signal import butter, sosfiltfilt

    sos = butter(2, cutoff_freq, btype=kind, fs=sample_rate, output="sos")
    out = sosfiltfilt(sos, _to_np(waveform), axis=-1)
    return torch.from_numpy(np.ascontiguousarray(out, dtype=np.float32))


def lowpass_biquad(waveform, sample_rate, cutoff_freq, Q=0.707):
    return _biquad("lowpass", waveform, sample_rate, cutoff_freq, Q)


def highpass_biquad(waveform, sample_rate, cutoff_freq, Q=0.707):
    return _biquad("highpass", waveform, sample_rate, cutoff_freq, Q)


def save(*_a, **_kw):
    raise RuntimeError("Hamoru Beat では音声の保存に torchaudio を使いません")


def install() -> bool:
    """torchaudio が無いときだけ、代わりを sys.modules に入れる。入れたら True。"""
    try:
        import torchaudio  # noqa: F401

        return False
    except ImportError:
        pass
    mod = types.ModuleType("torchaudio")
    fn = types.ModuleType("torchaudio.functional")
    fn.resample, fn.lowpass_biquad, fn.highpass_biquad = resample, lowpass_biquad, highpass_biquad
    mod.functional, mod.save, mod.__version__ = fn, save, "0+hamoru-shim"
    sys.modules["torchaudio"], sys.modules["torchaudio.functional"] = mod, fn
    return True
