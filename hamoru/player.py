"""v1.6：Python 側の再生エンジン（DEVLOG #80）。

アプリの窓の中の Web Audio は Windows のミキサー（共有モード）しか使えないため、
分離したトラックを sounddevice（PortAudio・MIT）で WASAPI へ直接出す。
- 出力先を選べる（例：声卡伴奏＝配信に乗る／声卡监听＝自分の耳だけ）
- 排他モード（Windows のミキサーを通さない）。開けないときは共有モードに自動で戻す
- 再生・一時停止・移動・切り替えは短いフェードで「プツッ」という音を防ぐ
- 曲の読み込みは番号付きで、あとから選んだ曲が必ず勝つ（2 曲が混ざらない）
sounddevice がないときは available=False を返し、画面は今までの Web Audio で再生する。
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

try:  # 入っていない環境（更新前のインストーラー版など）でも起動できるように
    import sounddevice as sd
except Exception:  # noqa: BLE001
    sd = None

FADE_SEC = 0.012
DEFAULT_LEVELS = {"lead": 1.0, "backing": 1.0, "inst": 0.85}


_com = threading.local()


def _com_init() -> None:
    """WASAPI は呼び出すスレッドごとに COM の初期化が要る（サーバーの作業スレッドから開くと
    AUDCLNT_E_UNSUPPORTED_FORMAT で失敗していた）。"""
    if getattr(_com, "done", False):
        return
    try:
        import ctypes

        ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    except Exception:  # noqa: BLE001
        pass
    _com.done = True


def available() -> bool:
    return sd is not None


def _wasapi() -> dict | None:
    if sd is None:
        return None
    for h in sd.query_hostapis():
        if "WASAPI" in h["name"]:
            return h
    return None


def list_devices(refresh: bool = False) -> list[dict]:
    """WASAPI の出力先の一覧。"""
    if sd is None:
        return []
    _com_init()
    if refresh and not engine.stream_open():
        try:  # 抜き差しした機器を見えるようにする
            sd._terminate()
            sd._initialize()
        except Exception:  # noqa: BLE001
            pass
    ha = _wasapi()
    if not ha:
        return []
    out = []
    for i in ha["devices"]:
        d = sd.query_devices(i)
        if d["max_output_channels"] > 0:
            out.append({"name": d["name"], "default": i == ha["default_output_device"],
                        "samplerate": int(d["default_samplerate"])})
    return out


def _device_index(name: str) -> int | None:
    ha = _wasapi()
    if not ha:
        return None
    if name:
        for i in ha["devices"]:
            d = sd.query_devices(i)
            if d["name"] == name and d["max_output_channels"] > 0:
                return i
    return ha["default_output_device"] if ha["default_output_device"] >= 0 else None


def _read_stem(path: Path, sr: int) -> np.ndarray:
    import soundfile as sf

    data, file_sr = sf.read(str(path), dtype="float32", always_2d=True)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    if file_sr != sr:  # 44.1kHz → 48kHz などは、ここで 1 回だけ高品質に変換する
        import soxr

        data = soxr.resample(data, file_sr, sr, quality="VHQ").astype("float32")
    return np.ascontiguousarray(data)


class Engine:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.stream = None
        self.sr = 48000
        self.mode = ""  # "exclusive" / "shared"
        self.device_name = ""
        self.error = ""
        self.track_id: str | None = None
        self.stems: dict[str, np.ndarray] = {}
        self.length = 0
        self.pos = 0
        self.playing = False
        self.ended = False
        self.levels = dict(DEFAULT_LEVELS)
        self.muted: dict[str, bool] = {}
        self.cur_gain: dict[str, float] = {}
        self.master = 0.85
        self.cur_master = 0.85
        self.fade = 0.0  # 0..1
        self.fade_target = 0.0
        self.pending_seek: int | None = None
        self.peaks: dict[str, float] = {}
        self._load_no = 0
        self.want = {"device": "", "exclusive": False}

    # ---------- 出力先 ----------
    def stream_open(self) -> bool:
        return self.stream is not None

    def configure(self, device: str = "", exclusive: bool = False) -> dict:
        with self.lock:
            self.want = {"device": device or "", "exclusive": bool(exclusive)}
            was = self.stream is not None
        self.close()
        if was or self.stems:
            self.open()
        return self.status()

    def open(self) -> None:
        if sd is None or self.stream is not None:
            return
        _com_init()
        idx = _device_index(self.want["device"])
        if idx is None:
            self.error = "出力先が見つかりません"
            return
        info = sd.query_devices(idx)
        tries = []
        if self.want["exclusive"]:
            for r in dict.fromkeys([int(info["default_samplerate"]), 48000, 44100, 96000]):
                tries.append(("exclusive", r))
        tries.append(("shared", int(info["default_samplerate"])))
        last = ""
        for mode, rate in tries:
            try:
                extra = sd.WasapiSettings(exclusive=True) if mode == "exclusive" else None
                st = sd.OutputStream(device=idx, samplerate=rate, channels=2, dtype="float32",
                                     latency="low", extra_settings=extra, callback=self._callback)
                st.start()
            except Exception as e:  # noqa: BLE001
                last = str(e)
                continue
            new_sr = rate
            with self.lock:
                if self.stems and new_sr != self.sr and self.track_id:
                    # 出力の速さが変わったら読み直す（位置は秒で引き継ぐ）
                    sec = self.pos / self.sr
                    self.sr = new_sr
                    self._reload_locked(sec)
                self.sr = new_sr
                self.stream, self.mode, self.device_name = st, mode, info["name"]
                self.error = "" if (mode == "exclusive") == self.want["exclusive"] else "排他モードで開けなかったため、共有モードで再生しています"
            return
        self.error = f"出力先を開けませんでした: {last[:120]}"

    def close(self) -> None:
        st = self.stream
        self.stream = None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:  # noqa: BLE001
                pass

    def _ensure_stream(self) -> None:
        if self.stream is not None and not self.stream.active:  # 機器が抜けた・止まった
            self.close()
            self.error = "出力先が止まったため、開き直しました"
        if self.stream is None:
            self.open()

    # ---------- 曲 ----------
    def load(self, track_id: str, stem_paths: dict[str, Path], levels: dict | None = None,
             muted: dict | None = None) -> dict:
        with self.lock:
            self._load_no += 1
            no = self._load_no
            self.fade_target = 0.0
            self.playing = False
        self._ensure_stream()
        sr = self.sr
        stems = {s: _read_stem(p, sr) for s, p in stem_paths.items()}
        with self.lock:
            if no != self._load_no:  # あとから別の曲が選ばれた
                return self.status()
            if sr != self.sr:  # 読んでいる間に出力の速さが変わった
                stems = {s: _read_stem(p, self.sr) for s, p in stem_paths.items()}
            self.track_id = track_id
            self._paths = dict(stem_paths)
            self.stems = stems
            self.length = max((len(a) for a in stems.values()), default=0)
            self.pos, self.ended, self.pending_seek = 0, False, None
            if levels:
                self.levels.update({k: float(v) for k, v in levels.items()})
            self.muted = {k: bool(v) for k, v in (muted or {}).items()}
            self.cur_gain = {s: self._target_gain(s) for s in stems}
            self.peaks = {}
        return self.status()

    def _reload_locked(self, sec: float) -> None:
        paths = getattr(self, "_paths", {})
        self.stems = {s: _read_stem(p, self.sr) for s, p in paths.items()}
        self.length = max((len(a) for a in self.stems.values()), default=0)
        self.pos = min(self.length, int(sec * self.sr))

    def unload(self) -> None:
        with self.lock:
            self._load_no += 1
            self.playing, self.fade, self.fade_target = False, 0.0, 0.0
            self.stems, self.track_id, self.length, self.pos = {}, None, 0, 0

    # ---------- 操作 ----------
    def play(self) -> dict:
        self._ensure_stream()
        with self.lock:
            if not self.stems:
                return self.status()
            if self.pos >= self.length - int(0.05 * self.sr):
                self.pos = 0
            self.playing, self.ended, self.fade_target = True, False, 1.0
        return self.status()

    def pause(self) -> dict:
        with self.lock:
            self.fade_target = 0.0  # フェードが 0 になったところで止まる（コールバック側）
            if self.fade <= 0.0:
                self.playing = False
        return self.status()

    def seek(self, sec: float) -> dict:
        with self.lock:
            target = int(max(0.0, min(sec, self.length / self.sr if self.sr else 0)) * self.sr)
            if self.playing and self.fade > 0:
                self.pending_seek = target  # 一度フェードアウトしてから移る
                self.fade_target = 0.0
            else:
                self.pos = target
            self.ended = False
        return self.status()

    def _target_gain(self, s: str) -> float:
        return 0.0 if self.muted.get(s) else float(self.levels.get(s, 1.0))

    def set_stem(self, stem: str, level: float | None = None, muted: bool | None = None) -> None:
        with self.lock:
            if level is not None:
                self.levels[stem] = max(0.0, min(1.5, float(level)))
            if muted is not None:
                self.muted[stem] = bool(muted)

    def set_master(self, v: float) -> None:
        with self.lock:
            self.master = max(0.0, min(1.5, float(v)))

    # ---------- 音を作る（PortAudio のスレッド） ----------
    def _callback(self, outdata, frames, _time, _status) -> None:  # noqa: ANN001
        with self.lock:
            self.render(outdata, frames)

    def render(self, out: np.ndarray, frames: int) -> None:
        out.fill(0)
        if not self.stems or (not self.playing and self.fade <= 0.0):
            self.peaks = {}
            return
        step = 1.0 / max(1, int(FADE_SEC * self.sr))
        k = step * np.arange(1, frames + 1, dtype="float32")
        if self.fade_target > self.fade:
            ramp = np.minimum(self.fade_target, self.fade + k)
        elif self.fade_target < self.fade:
            ramp = np.maximum(self.fade_target, self.fade - k)
        else:
            ramp = np.full(frames, self.fade, dtype="float32")
        a, b = self.pos, self.pos + frames
        lin = np.linspace(0.0, 1.0, frames, dtype="float32")[:, None]
        peaks = {}
        for s, arr in self.stems.items():
            seg = arr[a:b]
            if not len(seg):
                peaks[s] = 0.0
                continue
            g0, g1 = self.cur_gain.get(s, 0.0), self._target_gain(s)
            g = g0 + (g1 - g0) * lin[: len(seg)]  # 音量の変化もなめらかに
            part = seg * g
            out[: len(seg)] += part
            peaks[s] = float(np.abs(part).max()) if len(part) else 0.0
            self.cur_gain[s] = g1
        m = self.cur_master + (self.master - self.cur_master) * lin[:, 0]
        self.cur_master = self.master
        out *= (ramp * m)[:, None]
        np.clip(out, -1.0, 1.0, out=out)
        self.peaks = peaks
        self.fade = float(ramp[-1])
        self.pos = min(b, self.length)
        if self.fade <= 0.0 and self.fade_target <= 0.0:
            if self.pending_seek is not None:
                self.pos, self.pending_seek = self.pending_seek, None
                self.fade_target = 1.0  # 移った先でフェードイン
            else:
                self.playing = False
        if self.pos >= self.length:
            self.playing, self.ended, self.fade, self.fade_target = False, True, 0.0, 0.0

    # ---------- 状態 ----------
    def status(self) -> dict[str, Any]:
        with self.lock:
            latency = float(self.stream.latency) if self.stream is not None else 0.0
            sr = self.sr or 48000
            pos = self.pending_seek if self.pending_seek is not None else self.pos
            t = pos / sr - (latency if self.playing else 0.0)
            return {
                "available": available(),
                "track_id": self.track_id,
                "playing": self.playing and self.fade_target > 0,
                "ended": self.ended,
                "time": max(0.0, t),
                "duration": self.length / sr if self.length else 0.0,
                "stems": list(self.stems),
                "levels": {s: round(self.peaks.get(s, 0.0), 3) for s in self.stems},
                "output": {"device": self.device_name, "mode": self.mode, "samplerate": sr,
                           "latency_ms": round(latency * 1000, 1), "open": self.stream is not None,
                           "want": dict(self.want)},
                "error": self.error,
                "now": time.monotonic(),
            }


engine = Engine()
