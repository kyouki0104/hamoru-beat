"""録音（v2.4・DEVLOG #97）：伴奏を流しながら、マイクの声だけを録る。

- マイクの音は届いた順にそのままディスクへ書く（途中でマイクが抜けても、アプリが落ちても、そこまでは残る）。
- 「どの位置の音がいつ耳に届いたか」（player.Engine.epochs）と「マイクの音がいつ届いたか」を突き合わせ、
  録り終わってから曲の時間に並べ直す。一時停止・移動・音切れがあっても、声は歌った場所に置かれる。
- 1 回分（テイク）は data/recordings/<id>/ に、声 voice.wav と伴奏 inst.wav を分けて置く（24 bit）。
- 耳に返す音量（伴奏・ハモリ・原唱・マイク）は、録れる音に影響しない。
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from . import config, jukebox, library, pitch, player

log = logging.getLogger("hamoru.recorder")
DIR = config.DATA_DIR / "recordings"
CHANNELS = ("1", "2", "stereo")
COUNT_SEC, TAIL_SEC, LOST_SEC = 3.0, 0.4, 1.5
BUSY = "録音中は曲を替えられません。先に録音を止めてください"
FORMATS = {"wav": ("WAV", "PCM_24"), "flac": ("FLAC", "PCM_24"), "mp3": ("MP3", None)}


def list_inputs() -> list[dict[str, Any]]:
    if player.sd is None:
        return []
    player._com_init()
    ha = player._wasapi()
    if not ha:
        return []
    out = []
    for i in ha["devices"]:
        d = player.sd.query_devices(i)
        if d["max_input_channels"] > 0:
            out.append({"name": d["name"], "default": i == ha["default_input_device"], "channels": d["max_input_channels"],
                        "samplerate": int(d["default_samplerate"])})
    return out


def _input_index(name: str) -> int | None:
    ha = player._wasapi()
    if not ha:
        return None
    for i in ha["devices"] if name else ():
        d = player.sd.query_devices(i)
        if d["name"] == name and d["max_input_channels"] > 0:
            return i
    return ha["default_input_device"] if ha["default_input_device"] >= 0 else None


# ---------- マイク ----------
class Mic:
    """マイクを開いて、レベル・高さを見せ、録っている間はファイルに書く。"""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.stream: Any = None
        self.sr, self.ch = 48000, 1
        self.pick = "1"
        self.force_ch = 0
        self.file: Any = None
        self.frames = 0  # 書いたフレーム数
        self.marks: list[tuple[int, float]] = []  # (フレーム番号, 「番号 0 の時刻」)
        self.peak, self.clipped, self.last_at, self.error = 0.0, False, 0.0, ""
        self.tail = np.zeros(0, dtype="float32")
        self.monitor = 0.0
        self._ring: list[np.ndarray] = []
        self._ring_n = 0

    def open(self, device: str, channel: str, sr: int, force_ch: int = 0) -> None:
        if player.sd is None:
            raise ValueError("sounddevice が入っていません")
        if channel not in CHANNELS:
            raise ValueError("声の入力が正しくありません")
        self.close()
        player._com_init()
        idx = _input_index(device)
        if idx is None:
            raise ValueError("マイクが見つかりません")
        have = player.sd.query_devices(idx)["max_input_channels"]
        self.pick, self.sr, self.error = channel, sr, ""
        self.ch = 1 if have == 1 else 2
        self.force_ch = force_ch
        try:
            st = player.sd.InputStream(device=idx, samplerate=sr, channels=self.ch, dtype="float32", latency="low",
                                       extra_settings=player.sd.WasapiSettings(auto_convert=True), callback=self._callback)
            st.start()
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"マイクを開けませんでした: {str(e)[:120]}") from e
        self.last_at, self.stream = time.monotonic(), st

    def close(self) -> None:
        st, self.stream = self.stream, None
        if st is not None:
            for fn in (st.stop, st.close):
                try:
                    fn()
                except Exception:  # noqa: BLE001  抜けた機器
                    pass
        self.peak, self._ring, self._ring_n = 0.0, [], 0

    def alive(self) -> bool:
        return self.stream is not None and time.monotonic() - self.last_at < LOST_SEC

    @property
    def out_ch(self) -> int:
        return self.force_ch or (2 if self.pick == "stereo" and self.ch == 2 else 1)

    def _callback(self, data, frames, tm, _status) -> None:  # noqa: ANN001
        self.feed(data.copy(), tm.inputBufferAdcTime)

    def feed(self, data: np.ndarray, adc: float) -> None:
        x = (data if data.shape[1] == 2 else np.repeat(data, 2, axis=1)) if self.out_ch == 2 else data[:, min(1 if self.pick == "2" else 0, data.shape[1] - 1)][:, None]
        with self.lock:
            self.last_at = time.monotonic()
            self.peak = max(float(np.abs(x).max()) if len(x) else 0.0, self.peak * 0.85)
            self.clipped = self.clipped or self.peak >= 0.99
            self.tail = np.concatenate([self.tail, x.mean(axis=1)])[-int(self.sr * 0.09):]
            if self.file is not None:
                base = adc - self.frames / self.sr
                self.marks.append((self.frames, base))
                self.file.write(x.astype("<f4").tobytes())
                self.frames += len(x)
            if self.monitor > 0:
                self._ring.append(np.repeat(x, 2, axis=1) if x.shape[1] == 1 else x)
                self._ring_n += len(x)
                while self._ring_n > self.sr * 0.12 and len(self._ring) > 1:  # たまりすぎたら捨てて、遅れを増やさない
                    self._ring_n -= len(self._ring.pop(0))

    def play_back(self, frames: int) -> np.ndarray | None:
        """マイクの返し（player のコールバックから）。"""
        if self.monitor <= 0 or not self.lock.acquire(blocking=False):
            return None
        try:
            if self._ring_n < frames:
                return None
            buf = np.concatenate(self._ring)
            out, rest = buf[:frames], buf[frames:]
            self._ring, self._ring_n = ([rest], len(rest)) if len(rest) else ([], 0)
            return out * self.monitor
        finally:
            self.lock.release()

    def status(self) -> dict[str, Any]:
        with self.lock:
            tail, sr = self.tail, self.sr
            st = {"open": self.stream is not None, "peak": round(self.peak, 3), "clipped": self.clipped}
        midi = None
        if len(tail) >= int(sr * 0.09) and st["peak"] > 0.01:
            k = max(1, round(sr / pitch.SR))
            x = tail[: len(tail) // k * k].reshape(-1, k).mean(axis=1)  # 粗く間引く（高さを見るだけ）
            v = pitch.yin(x[None, :], sr / k)[0]
            midi = None if np.isnan(v) else round(float(v), 1)
        return {**st, "midi": midi}


# ---------- 並べ直し ----------
def _segments(marks: list[tuple[int, float]], total: int) -> list[tuple[int, int, float]]:
    """マイクの音を、時刻が続いているかたまりに分ける（取りこぼし・抜き差し・替えたところで切る）。(始め, 終わり, 番号 0 の時刻)"""
    out: list[tuple[int, int, float]] = []
    first = 0
    for k in range(1, len(marks) + 1):
        if k == len(marks) or abs(marks[k][1] - marks[k - 1][1]) > 0.03:
            stop = marks[k][0] if k < len(marks) else total
            out.append((marks[first][0], stop, float(np.median([m[1] for m in marks[first:k]]))))
            first = k
    return out


def assemble(mic: np.ndarray, marks: list[tuple[int, float]], epochs: list[dict[str, Any]], begin: float, end: float,
             sr: int, offset: float = 0.0) -> np.ndarray:
    """マイクの音を曲の時間に並べる。offset（秒）が正なら、声をその分だけ前へ。"""
    out = np.zeros((max(0, round((end - begin) * sr)), mic.shape[1]), dtype="float32")
    segs = _segments(marks, len(mic)) if marks and len(mic) else []
    for e in epochs:
        heard0 = float(np.median(e["bases"])) + offset  # 位置 0 の音が耳に届く時刻
        a, b = max(e["start"] / e["sr"], begin), min(e["end"] / e["sr"], end)
        for lo, hi, base in segs:
            shift = round((heard0 - base) * sr)  # 曲の位置（フレーム）→ マイクの番号
            i, k = max(round(a * sr) + shift, lo), min(round(b * sr) + shift, hi)
            o = i - shift - round(begin * sr)
            n = min(k - i, len(out) - o)
            if n > 0 and o >= 0:
                out[o:o + n] = mic[i:i + n]
    return out


def _edges(x: np.ndarray, sr: int) -> np.ndarray:
    """録り始めと終わりの「プツッ」を消す。"""
    n = min(int(sr * 0.005), len(x) // 2)
    if n:
        r = np.linspace(0, 1, n, dtype="float32")[:, None]
        x[:n] *= r
        x[-n:] *= r[::-1]
    return x


def _db(x: np.ndarray) -> float | None:
    p = float(np.abs(x).max()) if x.size else 0.0
    return round(20 * np.log10(p), 1) if p > 1e-6 else None


# ---------- テイク ----------
def _dir(take_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}", take_id):
        raise ValueError("録音が見つかりません")
    return DIR / take_id


def read(take_id: str) -> dict[str, Any]:
    try:
        return json.loads((_dir(take_id) / "take.json").read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError("録音が見つかりません") from e


def _write(take: dict[str, Any]) -> None:
    p = DIR / take["id"] / "take.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(take, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def takes() -> list[dict[str, Any]]:
    out = []
    for p in DIR.glob("*/take.json") if DIR.exists() else ():
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda t: t["created_at"], reverse=True)


def backing_mix(track_id: str, begin: float, end: float, sr: int, key: int = 0) -> np.ndarray:
    """録音に添える伴奏。伴奏＋ハモリ（区間のオン・オフどおり）。原唱は入れない。"""
    tuned: dict[str, np.ndarray] = {}
    if key:  # 歌ったときと同じ切り方になるように、再生と同じく全部のトラックをまとめて変える
        ps = {s: p for s in library.read_meta(track_id).get("stems", []) if (p := library.stem_path(track_id, s)).exists()}
        tuned = player.stretch(player._read_all(ps, sr), 1.0, sr, key)
    n = round((end - begin) * sr)
    out = np.zeros((n, 2), dtype="float32")
    for s in ("inst", "backing"):
        p = library.stem_path(track_id, s)
        if not p.exists():
            continue
        x = (tuned[s] if s in tuned else player._read_stem(p, sr))[round(begin * sr): round(begin * sr) + n]
        if s == "backing":
            g = np.ones(len(x), dtype="float32")
            for sec in library.read_meta(track_id).get("harmony_sections") or []:
                if not sec["on"]:
                    g[max(0, round((sec["start"] - begin) * sr)): max(0, round((sec["end"] - begin) * sr))] = 0
            x = x * g[:, None]
        out[: len(x)] += x
    return out


def finish(folder: Path, st: dict[str, Any], epochs: list[dict[str, Any]], marks: list[tuple[int, float]]) -> dict[str, Any] | None:
    """mic.pcm を曲の時間に並べ直して、1 つのテイクにする。声が録れていなければ None。"""
    import soundfile as sf

    sr = st["sr"]
    raw = np.fromfile(folder / "mic.pcm", dtype="<f4")
    mic = raw[: len(raw) // st["ch"] * st["ch"]].reshape(-1, st["ch"])
    begin = st["begin"]
    last = max((e["end"] / e["sr"] for e in epochs), default=begin)
    end = min(st["end"], last)
    if end - begin < 0.5 or not len(mic):
        return None
    voice = _edges(assemble(mic, marks, epochs, begin, end, sr, st["offset_ms"] / 1000), sr)
    sf.write(folder / "voice.wav", voice, sr, subtype="PCM_24")
    warn = st.get("warn", "")
    try:
        inst = backing_mix(st["track_id"], begin, end, sr, st.get("key", 0))
        top = float(np.abs(inst).max()) if inst.size else 0
        sf.write(folder / "inst.wav", inst / top if top > 1 else inst, sr, subtype="PCM_24")
    except Exception:  # noqa: BLE001  曲が消されていても、声は残す
        log.exception("伴奏の書き出し")
        inst, warn = np.zeros((0, 2)), warn or "伴奏を書き出せませんでした"
    take = {"id": folder.name, "track_id": st["track_id"], "title": st["title"], "artist": st["artist"], "created_at": st["created_at"],
            "begin": round(begin, 3), "end": round(end, 3), "duration": round(end - begin, 3), "whole": st["whole"], "sr": sr, "key": st.get("key", 0),
            "channels": st["ch"], "voice_db": _db(voice), "inst_db": _db(inst), "warn": warn, "clean": False,
            "mix": {"voice": 0.8, "inst": 0.75, "voice_muted": False, "inst_muted": False, "align_ms": 0}}
    _write(take)
    (folder / "mic.pcm").unlink(missing_ok=True)
    (folder / "state.json").unlink(missing_ok=True)
    return take


def recover() -> int:
    """前回、録音中にアプリが終わった分を仕上げる。"""
    n = 0
    for p in DIR.glob("*/state.json") if DIR.exists() else ():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            d["st"]["warn"] = "録音中にアプリが終わったため、途中までです"
            if finish(p.parent, d["st"], d["epochs"], [tuple(m) for m in d["marks"]]):
                n += 1
            else:
                shutil.rmtree(p.parent, ignore_errors=True)
        except Exception:  # noqa: BLE001  直せないものは消さずに残す
            log.exception("録音の復旧 %s", p.parent.name)
    return n


# ---------- 録音の進行 ----------
class Recorder:
    def __init__(self, engine: Any = None, box: Any = None, mic: Any = None) -> None:
        self.engine, self.box, self.mic = engine or player.engine, box or jukebox.box, mic or Mic()
        self.lock = threading.RLock()
        self.state = "idle"  # idle / test / count / rec / saving
        self.st: dict[str, Any] = {}
        self.folder: Path | None = None
        self.count_until = 0.0
        self.last_take: str | None = None
        self.message = ""
        self._gen = 0

    @staticmethod
    def prefs() -> dict[str, Any]:
        return config.load_settings()["record"]

    def set_prefs(self, patch: dict[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        for k, v in patch.items():
            if k == "device":
                clean[k] = str(v)[:200]
            elif k == "channel" and v in CHANNELS:
                clean[k] = v
            elif k == "countdown":
                clean[k] = bool(v)
            elif k == "offset_ms":
                clean[k] = max(-500, min(500, int(v)))
            elif k == "monitor":
                clean[k] = jukebox._clamp(v)
            elif k == "levels":
                clean[k] = {s: jukebox._clamp(x) for s, x in v.items() if s in library.STEM_NAMES}
            else:
                raise ValueError("録音の設定が正しくありません")
        if self.state in ("count", "rec", "saving") and clean.keys() & {"channel"}:
            raise ValueError("録音中は声の入力を替えられません")
        p = config.save_settings({"record": clean})["record"]
        self.mic.monitor = p["monitor"]
        if self.state in ("count", "rec"):
            for s, v in clean.get("levels", {}).items():
                self.engine.set_stem(s, v, False)
            if "device" in clean:
                self._swap_mic(p)
        elif self.state == "test" and clean.keys() & {"device", "channel"}:
            self.mic.open(p["device"], p["channel"], self.engine.sr)
        return p

    def _swap_mic(self, p: dict[str, Any]) -> None:
        """録音中にマイクを替える。時刻で並べるので、替えている間が無音になるだけ。録れる形（1ch / 2ch）は始めたときのまま。"""
        self.mic.open(p["device"], p["channel"], self.st["sr"], force_ch=self.st["ch"])
        self.message = ""

    # ---------- マイクの確認 ----------
    def test(self, on: bool) -> dict[str, Any]:
        with self.lock:
            if self.state in ("count", "rec", "saving"):
                raise ValueError("録音中です")
            if on:
                self.box._want()
                self.engine.set_tight(True)
                self.engine._ensure_stream()
                p = self.prefs()
                self.mic.clipped = False
                self.mic.open(p["device"], p["channel"], self.engine.sr)
                self.mic.monitor, self.engine.mic, self.state = p["monitor"], self.mic.play_back, "test"
            else:
                self.engine.mic, self.state = None, "idle"
                self.mic.close()
                self.engine.set_tight(False)
        return self.status()

    # ---------- 開始 ----------
    def start(self, track_id: str, begin: float = 0.0, end: float | None = None) -> dict[str, Any]:
        try:
            return self._start(track_id, begin, end)
        except Exception:
            if self.state == "idle":  # 始められなかった。再生用の余裕のある出し方に戻す
                self.engine.set_tight(False)
            raise

    def _start(self, track_id: str, begin: float, end: float | None) -> dict[str, Any]:
        with self.lock:
            if self.state in ("count", "rec", "saving"):
                raise ValueError("録音中です")
            meta = library.read_meta(track_id)
            p = self.prefs()
            if self.engine.k != 1 or self.engine.rate != 1:  # 録音はいつも元の速さで
                self.engine.set_rate(1.0)
            if self.engine.track_id == track_id:
                self.engine.pause()
                self.engine.seek(0)
            elif not self.box.open(track_id, play=False):
                raise jukebox.NoTrack("曲が見つかりません")
            self.engine.set_loop()  # 録音中は A-B リピートをしない
            self.box._want()
            self.engine.set_tight(True)
            self.engine._ensure_stream()
            total = self.engine.length / self.engine.sr
            end = min(end or total, total)
            if not 0 <= begin < end - 0.5:
                raise ValueError("録音する範囲が短すぎます")
            sr = self.engine.sr
            self.mic.open(p["device"], p["channel"], sr)
            self.folder = DIR / uuid.uuid4().hex[:12]
            self.folder.mkdir(parents=True)
            self.st = {"track_id": track_id, "title": meta.get("title", ""), "artist": meta.get("artist", ""), "created_at": time.time(),
                       "begin": begin, "end": end, "whole": begin <= 0 and end >= total - 0.5, "sr": sr, "ch": self.mic.out_ch,
                       "offset_ms": p["offset_ms"], "key": self.engine.key}
            self.mic.clipped, self.mic.monitor, self.message = False, p["monitor"], ""
            self.engine.mic = self.mic.play_back
            for s in library.STEM_NAMES:
                self.engine.set_stem(s, p["levels"].get(s, 0.0), False)
            self.box.hold = BUSY
            self._gen += 1
            self.count_until = time.monotonic() + (COUNT_SEC if p["countdown"] else 0)
            self.state = "count"
            threading.Thread(target=self._run, args=(self._gen,), daemon=True, name="hamoru-recorder").start()
        return self.status()

    def _begin(self) -> None:
        with self.mic.lock:
            self.mic.frames, self.mic.marks = 0, []
            self.mic.file = (self.folder / "mic.pcm").open("wb", buffering=0)
        self.engine.epochs = []
        self.engine.seek(self.st["begin"])
        self.state = "rec"
        self.engine.play()

    def _snapshot(self) -> tuple[list, list]:
        with self.engine.lock:
            ep = [{**e, "bases": e["bases"][:: max(1, len(e["bases"]) // 500)]} for e in self.engine.epochs]
        with self.mic.lock:
            return ep, list(self.mic.marks)

    def _run(self, gen: int) -> None:
        saved = 0.0
        try:
            while self._gen == gen and self.state in ("count", "rec"):
                time.sleep(0.03)
                now = time.monotonic()
                with self.lock:
                    if self._gen != gen:
                        return
                    if self.state == "count" and now >= self.count_until:
                        self._begin()
                        continue
                    if self.state != "rec":
                        continue
                    if not self.mic.alive() and not self.message:
                        # 抜けた。止めて待つ。別のマイクを選べば続けられ、止めればそこまでが残る
                        self.engine.pause()
                        self.message = "マイクが止まりました。ここまでの録音は残っています"
                    if self.engine.track_id != self.st["track_id"]:
                        self._end_soon(gen)
                        return
                    if self.engine.ended or self.engine.pos / self.engine.sr >= self.st["end"]:
                        self.engine.pause()
                        self._end_soon(gen)
                        return
                if now - saved > 2:  # アプリが落ちても並べ直せるように、時刻も書いておく
                    saved = now
                    self._save_state()
        except Exception:  # noqa: BLE001
            log.exception("録音")
            self._end_soon(gen)

    def _save_state(self) -> None:
        ep, marks = self._snapshot()
        if self.folder and self.folder.exists():
            tmp = self.folder / "state.tmp"
            tmp.write_text(json.dumps({"st": self.st, "epochs": ep, "marks": marks}), encoding="utf-8")
            tmp.replace(self.folder / "state.json")

    def _end_soon(self, gen: int) -> None:
        if self._gen == gen and self.state in ("count", "rec"):
            self.state = "saving"
            threading.Thread(target=self._finish, daemon=True).start()

    # ---------- 操作 ----------
    def pause(self, on: bool) -> dict[str, Any]:
        with self.lock:
            if self.state != "rec":
                raise ValueError("録音していません")
            if not on and not self.mic.alive():
                raise ValueError("マイクが止まっています。マイクを選び直してください")
            self.engine.pause() if on else self.engine.play()
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self.lock:
            if self.state == "count":
                self._cancel()
                return self.status()
            if self.state != "rec":
                raise ValueError("録音していません")
            self.engine.pause()
            self.state = "saving"
        self._finish()
        return self.status()

    def cancel(self) -> dict[str, Any]:
        """録った分を捨てる（録り直し）。"""
        with self.lock:
            if self.state in ("count", "rec"):
                self.engine.pause()
                self._cancel()
        return self.status()

    def _cancel(self) -> None:
        self._release()
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
        self.folder = None

    def _release(self) -> None:
        self._gen += 1
        self.engine.mic = None
        self.mic.close()
        with self.mic.lock:
            f, self.mic.file = self.mic.file, None
        if f:
            f.close()
        self.box.hold = ""
        p = self.box.prefs()
        for s in library.STEM_NAMES:
            self.engine.set_stem(s, p["levels"].get(s, 1.0), p["muted"].get(s, False))
        self.engine.set_tight(False)
        self.state = "idle"

    def _finish(self) -> None:
        """止めた直前の声は、まだマイクから届いている途中なので少し待つ。"""
        time.sleep(TAIL_SEC)
        with self.lock:
            folder, self.folder = self.folder, None
            if folder is None:
                return
            ep, marks = self._snapshot()
            st = {**self.st, "warn": self.message}
            try:
                self._release()
                self.state = "saving"
                (folder / "state.json").write_text(json.dumps({"st": st, "epochs": ep, "marks": marks}), encoding="utf-8")
                take = finish(folder, st, ep, marks)
                self.last_take = take["id"] if take else None
                if not take:
                    self.message = "短すぎるため、保存しませんでした"
                    shutil.rmtree(folder, ignore_errors=True)
            except Exception:  # noqa: BLE001  mic.pcm は残っているので、次の起動でもう一度仕上げる
                log.exception("録音の保存")
                self.message = "保存に失敗しました。録った音は残してあり、次に起動したときにもう一度仕上げます"
            finally:
                self.state = "idle"

    def status(self) -> dict[str, Any]:
        e = self.engine.status()
        rec = self.state in ("count", "rec", "saving")
        return {"state": self.state, "paused": self.state == "rec" and not e["playing"], "count": round(max(0.0, self.count_until - time.monotonic()), 1)
                if self.state == "count" else 0, "time": e["time"], "begin": self.st.get("begin", 0) if rec else 0,
                "end": self.st.get("end", 0) if rec else 0, "track_id": self.st.get("track_id") if rec else None,
                "mic": self.mic.status(), "message": self.message, "last_take": self.last_take}


# ---------- 録ったあと：声の位置合わせ、伴奏の漏れを減らす、混ぜて書き出す ----------
def _load(take_id: str, name: str) -> tuple[np.ndarray, int]:
    import soundfile as sf

    p = _dir(take_id) / name
    if not p.exists():
        raise ValueError("録音のファイルが見つかりません")
    return sf.read(str(p), dtype="float32", always_2d=True)


def _onsets(x: np.ndarray, sr: int, hop: float = 0.005) -> np.ndarray:
    n = int(sr * hop)
    m = x.mean(axis=1)
    m = m[: len(m) // n * n].reshape(-1, n)
    e = np.log1p(1000 * np.sqrt((m ** 2).mean(axis=1)))
    k = np.ones(5) / 5
    d = np.maximum(0, np.diff(np.convolve(e, k, "same"), prepend=e[:1]))
    return d - d.mean()


def suggest_align(take_id: str, limit: float = 0.4) -> int | None:
    """原唱の歌い出しと比べて、声を前へ何 ms ずらすと合うか。はっきりしないときは None。"""
    t = read(take_id)
    p = library.stem_path(t["track_id"], "lead")
    if not p.exists():
        raise ValueError("この曲にはメインボーカルのトラックがありません")
    voice, sr = _load(take_id, "voice.wav")
    a = round(t["begin"] * sr)
    lead = player._read_stem(p, sr)[a: a + len(voice)]
    x, y = _onsets(voice, sr), _onsets(lead, sr)
    n = min(len(x), len(y))
    lag = min(int(limit / 0.005), n // 3)
    x, y = x[:n], y[:n]
    norm = float(np.sqrt((x ** 2).sum() * (y ** 2).sum()))
    if norm <= 1e-9 or lag < 2:
        return None
    score = np.array([float((x[max(0, k): n + min(0, k)] * y[max(0, -k): n - max(0, k)]).sum()) for k in range(-lag, lag + 1)]) / norm
    best = int(score.argmax())
    return (best - lag) * 5 if score[best] > 0.25 else None


def remove_leak(take_id: str, on: bool) -> dict[str, Any]:
    """スピーカーからマイクに入った伴奏を減らす。元の声は残し、いつでも戻せる。

    録音と同じ伴奏が手元にあるので、「伴奏がどう変わってマイクに入ったか」を周波数ごとに求めて引く。
    """
    import soundfile as sf

    t = read(take_id)
    out = _dir(take_id) / "voice_clean.wav"
    if on and not out.exists():
        voice, sr = _load(take_id, "voice.wav")
        inst, _ = _load(take_id, "inst.wav")
        out_x = np.stack([_cancel_leak(voice[:, c], inst[: len(voice)].mean(axis=1)) for c in range(voice.shape[1])], axis=1)
        sf.write(out, out_x, sr, subtype="PCM_24")
    t["clean"] = bool(on)
    _write(t)
    return t


def _cancel_leak(v: np.ndarray, ref: np.ndarray, size: int = 4096, taps: int = 3) -> np.ndarray:
    n = len(v)
    ref = np.pad(ref, (0, max(0, n - len(ref))))[:n]
    hop, win = size // 4, np.hanning(size + 1)[:-1].astype("float32")
    pad = size
    m = (n + 2 * pad - size) // hop + 1

    def spec(x: np.ndarray) -> np.ndarray:
        x = np.pad(x, (pad, pad))
        S = np.empty((m, size // 2 + 1), dtype="complex64")
        for i in range(m):
            S[i] = np.fft.rfft(x[i * hop: i * hop + size] * win)
        return S

    E, R = spec(v), spec(ref)
    for f in range(0, E.shape[1], 64):  # 周波数を少しずつ（長い曲でもメモリを使いすぎない）
        r, V = R[:, f: f + 64], E[:, f: f + 64]
        X = np.stack([np.pad(r, ((d, 0), (0, 0)))[:m] for d in range(taps)], axis=2)  # (時間, 周波数, 遅れ)
        A = np.einsum("tfi,tfj->fij", X.conj(), X)
        b = np.einsum("tfi,tf->fi", X.conj(), V)
        reg = np.trace(A, axis1=1, axis2=2).real[:, None, None] * 1e-4 + 1e-9
        H = np.linalg.solve(A + reg * np.eye(taps), b[..., None])[..., 0]
        E[:, f: f + 64] = V - np.einsum("tfi,fi->tf", X, H)
    out = np.zeros(n + 2 * pad, dtype="float32")
    for i in range(m):
        out[i * hop: i * hop + size] += np.fft.irfft(E[i], size).astype("float32") * win
    return out[pad: pad + n] / 1.5  # hann の 2 乗を 1/4 ずつ重ねた合計


def voice_file(t: dict[str, Any]) -> str:
    return "voice_clean.wav" if t.get("clean") else "voice.wav"


def set_mix(take_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    t = read(take_id)
    for k, v in patch.items():
        if k in ("voice", "inst"):
            t["mix"][k] = jukebox._clamp(v)
        elif k in ("voice_muted", "inst_muted"):
            t["mix"][k] = bool(v)
        elif k == "align_ms":
            t["mix"][k] = max(-500, min(500, int(v)))
    _write(t)
    if player.engine.track_id == f"take:{take_id}":
        _apply_mix(t)
    return t


def _apply_mix(t: dict[str, Any]) -> None:
    e, m = player.engine, t["mix"]
    e.set_stem("lead", m["voice"], m["voice_muted"])
    e.set_stem("inst", m["inst"], m["inst_muted"])
    e.set_shift("lead", max(0, -m["align_ms"]) / 1000)  # 声を後ろへ
    e.set_shift("inst", max(0, m["align_ms"]) / 1000)  # 声を前へ＝伴奏を後ろへ


def preview(take_id: str) -> dict[str, Any]:
    """混ぜた音を、設定の出力先で聴く（音量・位置合わせは聴きながら変えられる）。"""
    if rec.state != "idle":
        raise ValueError("録音中です")
    t = read(take_id)
    e = player.engine
    jukebox.box._want()
    d = _dir(take_id)
    e.load(f"take:{take_id}", {"lead": d / voice_file(t), "inst": d / "inst.wav"})
    _apply_mix(t)
    return e.play()


def mixdown(take_id: str, safe: bool = True) -> tuple[np.ndarray, int]:
    t = read(take_id)
    m = t["mix"]
    v, sr = _load(take_id, voice_file(t))
    out = np.zeros((len(v), 2), dtype="float32")
    if not m["inst_muted"] and (_dir(take_id) / "inst.wav").exists():
        i, _ = _load(take_id, "inst.wav")
        out[: len(i)] += i[: len(out)] * m["inst"]
    if not m["voice_muted"]:
        v = np.repeat(v, 2, axis=1) if v.shape[1] == 1 else v
        s = round(m["align_ms"] / 1000 * sr)
        v = v[s:] if s > 0 else np.pad(v, ((-s, 0), (0, 0)))
        v = v[: len(out)]
        out[: len(v)] += v * m["voice"]
    top = float(np.abs(out).max()) if out.size else 0
    if safe and top > 0.98:  # 音割れするときだけ全体を下げる
        out *= 0.98 / top
    return np.clip(out, -1, 1), sr


def export(take_id: str, formats: list[str], dest: str = "", safe: bool = True) -> list[str]:
    import soundfile as sf

    want = [f for f in dict.fromkeys(formats) if f in FORMATS]
    if not want:
        raise ValueError("書き出す形式を選んでください")
    t = read(take_id)
    x, sr = mixdown(take_id, safe)
    if dest:
        from .extras import folder_ok

        folder = folder_ok(dest)
    else:
        folder = _dir(take_id) / "export"
        folder.mkdir(exist_ok=True)
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", f"{t['title']} - {time.strftime('%Y%m%d-%H%M', time.localtime(t['created_at']))}").strip(". ")[:80]
    out = []
    for f in want:
        fmt, sub = FORMATS[f]
        y, r = x, sr
        if f == "mp3" and sr not in (44100, 48000, 32000):  # MP3 は 48 kHz まで
            import soxr

            y, r = soxr.resample(x, sr, 48000), 48000
        p = folder / f"{stem}.{f}"
        sf.write(p, y, r, format=fmt, subtype=sub, **({"compression_level": 0.1, "bitrate_mode": "VARIABLE"} if f == "mp3" else {}))
        out.append(p.name)
    return out


def trash(take_ids: list[str]) -> int:
    """Windows のごみ箱へ（元に戻せる）。"""
    if rec.state == "saving":
        raise ValueError("録音を保存しています。少し待ってください")
    n = 0
    for i in dict.fromkeys(take_ids):
        d = _dir(i)
        if not d.exists():
            continue
        if player.engine.track_id == f"take:{i}":
            player.engine.unload()
        _recycle(d)
        n += not d.exists()
    return n


def _recycle(p: Path) -> None:
    import ctypes
    from ctypes import wintypes as w

    class OP(ctypes.Structure):
        _fields_ = [("hwnd", w.HWND), ("func", w.UINT), ("src", w.LPCWSTR), ("dst", w.LPCWSTR), ("flags", ctypes.c_uint16),
                    ("aborted", w.BOOL), ("map", w.LPVOID), ("title", w.LPCWSTR)]

    buf = ctypes.create_unicode_buffer(str(p.resolve()) + "\0")
    op = OP(None, 3, ctypes.cast(buf, w.LPCWSTR), None, 0x40 | 0x10 | 0x400 | 0x4, False, None, None)  # 元に戻せる・確認なし・静かに
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)):
        raise ValueError("ごみ箱に入れられませんでした")


def reveal(take_id: str | None = None) -> None:
    import subprocess

    p = _dir(take_id) if take_id else DIR
    p.mkdir(parents=True, exist_ok=True) if not take_id else read(take_id)
    subprocess.Popen(["explorer", str(p.resolve())])


# ---------- 音の遅れを測る ----------
def calibrate(r: "Recorder", beats: int = 8) -> dict[str, Any]:
    """スピーカーから「カチッ」を鳴らしてマイクで拾い、時計の計算とのずれ（ms）を求めて保存する。"""
    sr0 = r.engine.sr
    with r.lock:
        if r.state in ("count", "rec", "saving"):
            raise ValueError("録音中です")
        r.box._want()
        r.engine.set_tight(True)
        r.engine._ensure_stream()
        sr = r.engine.sr or sr0
        gap = int(0.5 * sr)
        click = (np.sin(2 * np.pi * 1800 * np.arange(int(0.012 * sr)) / sr) * np.hanning(int(0.012 * sr))).astype("float32") * 0.6
        x = np.zeros((gap * (beats + 1), 2), dtype="float32")
        for b in range(beats):
            x[gap * (b + 1) - gap // 2:][: len(click)] += click[:, None]
        p = r.prefs()
        r.mic.open(p["device"], p["channel"], sr)
        r.state = "saving"  # ほかの録音の操作を止める
        r.box.hold = BUSY
    tmp = DIR / "calibrate.pcm"
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        with r.mic.lock:
            r.mic.frames, r.mic.marks, r.mic.file = 0, [], tmp.open("wb", buffering=0)
        with r.engine.lock:
            r.engine.unload()
            r.engine.stems, r.engine.track_id, r.engine.length = {"inst": x}, "take:calibrate", len(x)
            r.engine.levels["inst"], r.engine.muted, r.engine.epochs, r.engine.sections, r.engine.shift = 1.0, {}, [], [], {}
        r.engine.play()
        t0 = time.monotonic()
        while not r.engine.ended and time.monotonic() - t0 < len(x) / sr + 3:
            time.sleep(0.05)
        time.sleep(TAIL_SEC)
        ep, marks = r._snapshot()
        with r.mic.lock:
            f, r.mic.file = r.mic.file, None
        f.close()
        ch = r.mic.out_ch
        mic = np.fromfile(tmp, dtype="<f4").reshape(-1, ch)
        ms = measure_delay(assemble(mic, marks, ep, 0, len(x) / sr, sr), x, sr)
    finally:
        tmp.unlink(missing_ok=True)
        with r.mic.lock:
            f, r.mic.file = r.mic.file, None
        if f:
            f.close()
        r.mic.close()
        r.engine.unload()
        r.engine.set_tight(False)
        r.box.hold = ""
        r.state = "idle"
    if ms is None:
        raise ValueError("音を拾えませんでした。スピーカーの音量を上げるか、イヤホンをマイクに近づけてください")
    r.set_prefs({"offset_ms": ms})
    return {"offset_ms": ms}


def measure_delay(mic: np.ndarray, ref: np.ndarray, sr: int, limit: float = 0.3) -> int | None:
    a, b = mic.mean(axis=1), ref.mean(axis=1)
    n = 1 << (len(a) + len(b)).bit_length()
    c = np.abs(np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n))
    k = int(limit * sr)
    c = np.concatenate([c[-k:], c[:k]])
    best = int(c.argmax())
    return round((best - k) / sr * 1000) if c[best] > 1e-4 and c[best] > 8 * np.median(c) else None


rec = Recorder()
