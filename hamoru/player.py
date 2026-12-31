"""v1.6：Python 側の再生エンジン（DEVLOG #80）。

アプリの窓の中の Web Audio は Windows のミキサー（共有モード）しか使えないため、
分離したトラックを sounddevice（PortAudio・MIT）で WASAPI へ直接出す。
- 出力先を選べる（例：声卡伴奏＝配信に乗る／声卡监听＝自分の耳だけ）
- 排他モード（Windows のミキサーを通さない）。開けないときは共有モードに自動で戻す
- 再生・一時停止・移動・切り替えは短いフェードで「プツッ」という音を防ぐ
- 排他モードでは、止めて数秒たつと出力先を放す（ほかのアプリが鳴らせるように。DEVLOG #87）
- 曲の読み込みは番号付きで、あとから選んだ曲が必ず勝つ（2 曲が混ざらない）
sounddevice がないときは available=False を返し、画面は今までの Web Audio で再生する。
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

try:  # 入っていない環境（更新前のインストーラー版など）でも起動できるように
    import sounddevice as sd
except Exception:  # noqa: BLE001
    sd = None

from .stretch import stretch

FADE_SEC = 0.012
CALM_LATENCY = 0.12  # 再生だけのときの余裕（秒）。画面の処理と重なっても途切れない（DEVLOG #115）
PEAK = 1.0  # 混ぜた音がこれを超えそうなときだけ、なめらかに下げる
IDLE_RELEASE_SEC = 5.0  # 排他で止めてから、出力先を放すまで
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
                        "samplerate": int(d["default_samplerate"]), "pairs": max(1, d["max_output_channels"] // 2), "exclusive_allowed": exclusive_allowed(d["name"])})
    return out


# Windows のサウンド設定「アプリケーションによりこのデバイスを排他的に制御できるようにする」（DEVLOG #84）。
# 機器の名前や言語に関係なく、Windows が出力先ごとに持っている値を読む（読むだけ・管理者の権限はいらない）。
_MM = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
_P_NAME = "{a45c254e-df1c-4efd-8020-67d146a850e0},2"
_P_IFACE = "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"
_P_EXCL = "{b3f8fa53-0004-438e-9003-51a46e139bfc},3"


def exclusive_allowed(device_name: str) -> bool | None:
    """True / False。わからないときは None。PortAudio の名前は「出力の名前 (機器の名前)」。"""
    try:
        import winreg
    except ImportError:
        return None
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _MM)
    except OSError:
        return None
    i = 0
    while True:
        try:
            sub = winreg.EnumKey(root, i)
        except OSError:
            return None
        i += 1
        try:
            if winreg.QueryValueEx(winreg.OpenKey(root, sub), "DeviceState")[0] != 1:
                continue  # 今は使っていない（抜いた・無効な）機器。同じ名前が残っていることがある
            props = winreg.OpenKey(root, sub + r"\Properties")
            name = winreg.QueryValueEx(props, _P_NAME)[0]
            iface = winreg.QueryValueEx(props, _P_IFACE)[0]
        except OSError:
            continue
        if device_name not in (f"{name} ({iface})", name):
            continue
        try:
            return bool(winreg.QueryValueEx(props, _P_EXCL)[0])
        except OSError:
            return True  # 値がない＝Windows の初期設定（許可）


EXCL_OFF_HINT = ("Windows の設定で、この出力の排他モードが許可されていません。"
                 "「サウンド」の設定（Win＋R で mmsys.cpl）→「再生」でこの出力を右クリック →「プロパティ」→「詳細」で、"
                 "「アプリケーションによりこのデバイスを排他的に制御できるようにする」にチェックを入れてください")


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


def _read_all(paths: dict[str, Path], sr: int) -> dict[str, np.ndarray]:
    """トラックを同時に読む（読み込みと変換は numpy の外で動くので、並べると早い）。"""
    from concurrent.futures import ThreadPoolExecutor

    if len(paths) < 2:
        return {s: _read_stem(p, sr) for s, p in paths.items()}
    with ThreadPoolExecutor(len(paths)) as ex:
        return dict(zip(paths, ex.map(lambda p: _read_stem(p, sr), paths.values())))


def _native_rate(paths: dict[str, Path]) -> int:
    import soundfile as sf

    try:
        return int(sf.info(str(next(iter(paths.values())))).samplerate)
    except (StopIteration, OSError, RuntimeError):
        return 0


def _stamp(paths: dict[str, Path], sr: int, k: float, key: int = 0) -> tuple:
    return (sr, k, key, tuple((s, str(p), p.stat().st_mtime_ns) for s, p in sorted(paths.items())))


class Engine:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        # 出力先の開け閉め用。取る順番は必ず io → lock（音を作る側は lock だけ）
        self.io = threading.RLock()
        self._idle_at: float | None = None
        self._watching = False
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
        self.shift: dict[str, int] = {}  # トラックを後ろへずらすフレーム数（録音の試聴で声を合わせる・v2.4）
        self.epochs: list[dict] = []  # 「どの位置の音が、いつ耳に届くか」。録音を曲に合わせるのに使う（v2.4）
        self.mic: Any = None  # マイクの返し。frames を渡すと (frames, 2) を返す関数（v2.4）
        self.sections: list[dict] = []  # ハモリの区間（v2.3）。区間の中だけ backing のオン・オフを決める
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
        self.rate = 1.0  # 選んだ速さ。k は今の stems に掛かっている速さ（録音の試聴では 1 のまま・v2.1）
        self.k = 1.0
        self.key = 0  # いまの stems に掛かっているキー（半音）。曲ごとに決める（#120）
        self.want_key = 0
        self.loop: tuple[float, float] | None = None  # A-B リピート（曲の秒・#120）
        self.tight = False  # 録音・マイクの返しでは、遅れを小さくする
        self.native = 0  # いまの曲の元の標本化周波数（排他モードでは、まずこれで開く）
        self.gain = 1.0  # 音割れ防止の、いまの倍率
        self._next: tuple | None = None  # 先に読んでおいた次の曲（stamp, stems）
        self.late = 0  # 音を作るのが間に合わなかった回数（診断用）
        self._cb_at = 0.0
        self._refused: set[int] = set()  # 排他で開けなかった標本化周波数
        self.pair = 0  # 出力の何組目を使うか（0 = 1/2、1 = 3/4 …）
        self.pairs = 1

    # ---------- 出力先 ----------
    def stream_open(self) -> bool:
        return self.stream is not None

    def configure(self, device: str = "", exclusive: bool = False, pair: int = 0) -> dict:
        with self.lock:
            self.want = {"device": device or "", "exclusive": bool(exclusive), "pair": int(pair)}
            self._refused, self._next = set(), None
        with self.io:
            was = self.stream is not None
            self.close()
            if was or self.stems:
                self.open()
        return self.status()

    def open(self) -> None:
        with self.io:
            self._open()
            if self.stream is not None and not self._watching:
                self._watching = True
                threading.Thread(target=self._watch, daemon=True, name="hamoru-player-idle").start()

    def set_tight(self, on: bool) -> None:
        """録音・マイクの返しのときだけ、遅れの小さい出し方に替える。"""
        with self.io:
            if self.tight == bool(on):
                return
            self.tight = bool(on)
            if self.stream is not None:
                self.close()
                self.open()

    def _watch(self) -> None:
        while True:
            time.sleep(1.0)
            try:
                self.release_if_idle(time.monotonic())
            except Exception:  # noqa: BLE001
                pass

    def release_if_idle(self, now: float) -> bool:
        """排他を選んでいるとき、止めて IDLE_RELEASE_SEC たったら出力先を放す。次の再生で開き直す。"""
        with self.io:
            with self.lock:
                busy = self.playing or self.fade > 0.0 or self.pending_seek is not None
                if self.stream is None or not self.want["exclusive"] or busy:
                    self._idle_at = None
                    return False
                if self._idle_at is None:
                    self._idle_at = now
                if now - self._idle_at < IDLE_RELEASE_SEC:
                    return False
                self._idle_at = None
            self.close()
            return True

    def _open(self) -> None:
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
            for r in dict.fromkeys([r for r in (self.native,) if r] + [int(info["default_samplerate"]), 48000, 44100, 96000]):
                tries.append(("exclusive", r))
        tries.append(("shared", int(info["default_samplerate"])))
        last = ""
        for mode, rate in tries:
            try:
                extra = sd.WasapiSettings(exclusive=True) if mode == "exclusive" else None
                pairs = max(1, int(info["max_output_channels"]) // 2)
                pair = min(max(0, int(self.want.get("pair", 0))), pairs - 1)
                st = sd.OutputStream(device=idx, samplerate=rate, channels=pairs * 2 if pair else 2, dtype="float32",
                                     latency="low" if self.tight else CALM_LATENCY, extra_settings=extra, callback=self._callback)
                st.start()
            except Exception as e:  # noqa: BLE001
                last = str(e)
                continue
            if sys.getswitchinterval() > 0.001:  # 音を作る番が早く回ってくるように
                sys.setswitchinterval(0.001)
            new_sr = rate
            with self.lock:
                if self.stems and new_sr != self.sr and self.track_id:
                    # 出力の速さが変わったら読み直す（位置は秒で引き継ぐ）
                    sec = self.pos / self.sr * self.k
                    self.sr = new_sr
                    self._reload_locked(sec)
                self.sr = new_sr
                self.stream, self.mode, self.device_name = st, mode, info["name"]
                self.pair, self.pairs = pair, pairs
                if (mode == "exclusive") == self.want["exclusive"]:
                    self.error = ""
                elif exclusive_allowed(info["name"]) is False:
                    self.error = EXCL_OFF_HINT
                else:
                    self.error = "排他モードで開けなかったため、共有モードで再生しています"
            return
        self.error = f"出力先を開けませんでした: {last[:120]}"

    def close(self) -> None:
        with self.io:
            st = self.stream
            self.stream = None
            if st is not None:
                try:
                    st.stop()
                except Exception:  # noqa: BLE001
                    pass
                try:  # 止めるのに失敗しても、必ず放す
                    st.close()
                except Exception:  # noqa: BLE001
                    pass

    def _ensure_stream(self) -> None:
        with self.io:
            if self.stream is not None and not self.stream.active:  # 機器が抜けた・止まった
                self.close()
                self.error = "出力先が止まったため、開き直しました"
            if self.stream is None:
                self.open()

    # ---------- 曲 ----------
    def load(self, track_id: str, stem_paths: dict[str, Path], levels: dict | None = None,
             muted: dict | None = None, key: int = 0) -> dict:
        with self.lock:
            self._load_no += 1
            no = self._load_no
            self.fade_target = 0.0
            self.playing = False
        self.native = _native_rate(stem_paths)
        with self.io:  # 排他では、曲と同じ標本化周波数で開き直す（変換しないで出す）
            if self.stream is not None and self.mode == "exclusive" and self.native and self.native != self.sr and self.native not in self._refused:
                with self.lock:  # 開き直すときに前の曲を読み直さない
                    self.stems, self.track_id, self.length, self.pos = {}, None, 0, 0
                self.close()
        self._ensure_stream()
        if self.mode == "exclusive" and self.native and self.sr != self.native:
            self._refused.add(self.native)  # この機器では開けない。毎回試さない
        sr = self.sr
        k = 1.0 if ":" in track_id else self.rate
        with self.lock:
            nxt, self._next = self._next, None
        if nxt and nxt[0] == _stamp(stem_paths, sr, k, key):
            stems = nxt[1]
        else:
            nxt = None
            stems = stretch(_read_all(stem_paths, sr), k, sr, key)
        with self.lock:
            if no != self._load_no:  # あとから別の曲が選ばれた
                return self.status()
            if sr != self.sr:  # 読んでいる間に出力の速さが変わった
                stems = stretch(_read_all(stem_paths, self.sr), k, self.sr, key)
            self.track_id, self.k, self.key, self.want_key, self.loop = track_id, k, key, key, None
            self.sections, self.shift, self.epochs = [], {}, []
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

    def prefetch(self, stem_paths: dict[str, Path], key: int = 0) -> None:
        """次の曲を先に読んでおく。終わったらすぐ次が鳴る。"""
        sr, k = self.sr, self.rate
        if self.mode == "exclusive" and _native_rate(stem_paths) not in (sr, *self._refused):
            return  # 出し方が変わる曲は、開き直してから読む
        stamp = _stamp(stem_paths, sr, k, key)
        if self._next and self._next[0] == stamp:
            return
        self._next = None
        stems = stretch(_read_all(stem_paths, sr), k, sr, key)
        with self.lock:
            self._next = (stamp, stems)

    def _reload_locked(self, sec: float) -> None:
        paths = getattr(self, "_paths", {})
        self.stems = stretch(_read_all(paths, self.sr), self.k, self.sr, self.key)
        self.length = max((len(a) for a in self.stems.values()), default=0)
        self.pos = min(self.length, int(sec / self.k * self.sr))

    def set_rate(self, rate: float) -> dict:
        """速さを変える。鳴っている曲は、できあがったところで同じ位置から切り替える。"""
        rate = round(max(0.5, min(2.0, float(rate))), 2)
        with self.lock:
            self.rate = rate
            if ":" in (self.track_id or ""):
                return self.status()
        return self._retune(rate, self.want_key)

    def set_key(self, key: int) -> dict:
        """いまの曲のキーを変える（半音）。速さと同じく、できあがったところで切り替える。"""
        with self.lock:
            if ":" in (self.track_id or ""):
                return self.status()
            self.want_key = max(-12, min(12, int(key)))
        return self._retune(self.rate, self.want_key)  # 速さを変えている途中でも、両方がそろう

    def _retune(self, rate: float, key: int) -> dict:
        with self.lock:
            self._tune_no = tune = getattr(self, "_tune_no", 0) + 1
            paths, sr, no = dict(getattr(self, "_paths", {})), self.sr, self._load_no
            if not self.stems or (self.k, self.key) == (rate, key):
                return self.status()
        stems = stretch(_read_all(paths, sr), rate, sr, key)
        with self.lock:
            if no != self._load_no or sr != self.sr or tune != self._tune_no:  # その間に曲や速さが替わった
                return self.status()
            f = self.k / rate
            self.stems, self.k, self.key = stems, rate, key
            self.length = max((len(a) for a in stems.values()), default=0)
            self.pos = min(self.length, int(self.pos * f))
            if self.pending_seek is not None:
                self.pending_seek = min(self.length, int(self.pending_seek * f))
            self.epochs = []
        return self.status()

    def unload(self) -> None:
        with self.lock:
            self._load_no += 1
            self.playing, self.fade, self.fade_target = False, 0.0, 0.0
            self.stems, self.track_id, self.length, self.pos = {}, None, 0, 0
            self._next = None

    # ---------- 操作 ----------
    def play(self) -> dict:
        with self.io:  # 開いた直後に、止まっているとみなされて放されないように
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
            target = int(max(0.0, min(sec / self.k, self.length / self.sr if self.sr else 0)) * self.sr)
            if self.playing and self.fade > 0:
                self.pending_seek = target  # 一度フェードアウトしてから移る
                self.fade_target = 0.0
            else:
                self.pos = target
            self.ended = False
        return self.status()

    def set_loop(self, a: float | None = None, b: float | None = None) -> dict:
        """A-B リピート。B を通ったら A に戻る。両方なければやめる。"""
        with self.lock:
            if a is None or b is None or not self.length:
                self.loop = None
            else:
                a, b = max(0.0, float(a)), min(float(b), self.length / self.sr * self.k - 0.05)  # 曲の最後まで行くと「終わり」になる
                if b - a < 1.0:
                    raise ValueError("A と B は 1 秒以上あけてください")
                self.loop = (a, b)
                if self.playing and self.pos >= int(b / self.k * self.sr):  # B は「いま」押すので、もう過ぎている
                    self.pending_seek, self.fade_target = int(a / self.k * self.sr), 0.0
        return self.status()

    def _target_gain(self, s: str, pos: int | None = None) -> float:
        if s == "backing" and self.sections and pos is not None:
            t = pos / (self.sr or 48000) * self.k
            for x in self.sections:
                if x["start"] <= t < x["end"]:
                    return self.levels.get(s, 1.0) if x["on"] else 0.0
        return 0.0 if self.muted.get(s) else self.levels.get(s, 1.0)

    def set_sections(self, sections: list[dict]) -> None:
        with self.lock:
            self.sections = list(sections)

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
    def _callback(self, outdata, frames, tm, _status) -> None:  # noqa: ANN001
        with self.lock:
            a, run = self.pos, self.playing
            now = time.perf_counter()
            if run and self._cb_at and self.stream is not None and now - self._cb_at > self.stream.latency + frames / self.sr:
                self.late += 1
            self._cb_at = now if run else 0.0
            whole = outdata
            if outdata.shape[1] > 2:  # 3/4 などの組に出す
                whole.fill(0)
                outdata = np.zeros((frames, 2), dtype="float32")
            self.render(outdata, frames)
            if run and tm is not None:
                self._note(a, min(a + frames, self.length), tm.outputBufferDacTime)
            if self.mic is not None:
                m = self.mic(frames)
                if m is not None:
                    outdata += m
                    np.clip(outdata, -1.0, 1.0, out=outdata)
            if whole is not outdata:
                whole[:, self.pair * 2: self.pair * 2 + 2] = outdata

    def _note(self, a: int, b: int, dac: float) -> None:
        """続いている間は 1 つの区間にまとめ、移動・一時停止・音切れで新しい区間にする。base は「位置 0 の時刻」。"""
        base = dac - a / self.sr
        e = self.epochs[-1] if self.epochs else None
        if e and e["end"] == a and abs(e["bases"][-1] - base) < 0.02:
            e["end"] = b
            if len(e["bases"]) < 200_000:
                e["bases"].append(base)
        elif b > a:
            self.epochs.append({"start": a, "end": b, "bases": [base], "sr": self.sr})

    def set_shift(self, stem: str, sec: float) -> None:
        with self.lock:
            self.shift[stem] = max(0, int(sec * self.sr))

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
            d = self.shift.get(s, 0)
            seg = arr[max(0, a - d):max(0, b - d)]
            if len(seg) < b - a and a < d < b:  # ずらした分の頭の無音
                seg = np.concatenate([np.zeros((d - a, 2), dtype="float32"), seg])[: b - a]
            if not len(seg):
                peaks[s] = 0.0
                continue
            g0, g1 = self.cur_gain.get(s, 0.0), self._target_gain(s, a)
            g = g0 + (g1 - g0) * lin[: len(seg)]  # 音量の変化もなめらかに
            part = seg * g
            out[: len(seg)] += part
            peaks[s] = float(np.abs(part).max()) if len(part) else 0.0
            self.cur_gain[s] = g1
        m = self.cur_master + (self.master - self.cur_master) * lin[:, 0]
        self.cur_master = self.master
        self._limit(out, b, frames, m)
        out *= (ramp * m)[:, None]
        np.clip(out, -1.0, 1.0, out=out)
        self.peaks = peaks
        self.fade = float(ramp[-1])
        self.pos = min(b, self.length)
        if self.loop and self.playing and self.pending_seek is None and self.fade_target > 0:
            e = int(self.loop[1] / self.k * self.sr)
            if a < e <= self.pos:  # B を通ったときだけ。B より後ろへ自分で移ったら戻さない
                self.pending_seek, self.fade_target = int(self.loop[0] / self.k * self.sr), 0.0
        if self.fade <= 0.0 and self.fade_target <= 0.0:
            if self.pending_seek is not None:
                self.pos, self.pending_seek = self.pending_seek, None
                self.fade_target = 1.0  # 移った先でフェードイン
            else:
                self.playing = False
        if self.pos >= self.length:
            self.playing, self.ended, self.fade, self.fade_target = False, True, 0.0, 0.0

    def _limit(self, out: np.ndarray, b: int, frames: int, m: np.ndarray) -> None:
        """音割れ防止。この区間と次の区間のいちばん大きい所を見て、超える前からなめらかに下げ、ゆっくり戻す。"""
        top = max(self.master, float(m[0]), 1e-6)
        here = float(np.abs(out).max()) * top
        nxt = np.zeros((frames, 2), dtype="float32")
        for s, arr in self.stems.items():
            d = self.shift.get(s, 0)
            if b >= d:
                seg = arr[b - d: b - d + frames]
                nxt[: len(seg)] += seg * self.cur_gain.get(s, 0.0)
        ahead = float(np.abs(nxt).max()) * top
        g0 = min(self.gain, PEAK / here if here > PEAK else 1.0)
        g1 = min(1.0, PEAK / here if here > PEAK else 1.0, PEAK / ahead if ahead > PEAK else 1.0,
                 g0 + frames / (0.4 * self.sr))
        if g0 < 1.0 or g1 < 1.0:
            out *= np.linspace(g0, g1, frames, dtype="float32")[:, None]
        self.gain = g1

    # ---------- 状態 ----------
    def status(self) -> dict[str, Any]:
        with self.lock:
            latency = float(self.stream.latency) if self.stream is not None else 0.0
            sr = self.sr or 48000
            pos = self.pending_seek if self.pending_seek is not None else self.pos
            t = (pos / sr - (latency if self.playing else 0.0)) * self.k
            return {
                "available": available(),
                "track_id": self.track_id,
                "playing": self.playing and self.fade_target > 0,
                "ended": self.ended,
                "time": max(0.0, t),
                "duration": self.length / sr * self.k if self.length else 0.0,
                "rate": self.rate,
                "key": self.key,
                "loop": list(self.loop) if self.loop else None,
                "stems": list(self.stems),
                "levels": {s: round(self.peaks.get(s, 0.0), 3) for s in self.stems},
                "output": {"device": self.device_name, "mode": self.mode, "samplerate": sr,
                           "latency_ms": round(latency * 1000, 1), "late": self.late, "open": self.stream is not None, "pair": self.pair, "pairs": self.pairs,
                           "want": dict(self.want)},
                "error": self.error,
                "now": time.monotonic(),
            }


engine = Engine()
