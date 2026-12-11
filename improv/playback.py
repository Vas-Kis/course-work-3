"""Прослуховування: запису і розпізнаних нот (простий синтезований звук) з відстеженням позиції."""
from __future__ import annotations

import numpy as np

SYNTH_SR = 22050


def synthesize(notes, sr: int = SYNTH_SR) -> np.ndarray:
    """Дуже простий «фортепіанний» звук: кілька обертонів, що затухають."""
    if not notes:
        return np.zeros(1, dtype=np.float32)
    total = max(n.end for n in notes) + 1.0
    out = np.zeros(int(total * sr), dtype=np.float32)
    for n in notes:
        dur = max(0.1, n.end - n.start) + 0.3
        t = np.arange(int(dur * sr)) / sr
        f = 440.0 * 2 ** ((n.pitch - 69) / 12)
        wave = sum((0.5 ** k) * np.sin(2 * np.pi * f * (k + 1) * t) for k in range(4) if f * (k + 1) < sr / 2)
        env = np.exp(-3.0 * t) * np.minimum(1.0, t / 0.005)
        tail = t > (dur - 0.3)
        env[tail] *= np.linspace(1, 0, tail.sum())
        seg = (wave * env * (n.velocity / 127.0) * 0.15).astype(np.float32)
        i = int(n.start * sr)
        out[i: i + len(seg)] += seg[: len(out) - i]
    peak = np.max(np.abs(out))
    if peak > 1.0:
        out /= peak
    return out


class Player:
    """Відтворення через власний потік виводу, щоб знати, яка секунда звучить зараз."""

    def __init__(self):
        self.stream = None
        self.audio = None
        self.sr = 0
        self.pos = 0
        self.start_sec = 0.0

    def play(self, audio: np.ndarray, sr: int, start_sec: float = 0.0):
        import sounddevice as sd
        self.stop()
        self.audio = np.ascontiguousarray(audio, dtype=np.float32)
        self.sr = sr
        self.pos = min(len(self.audio), max(0, int(start_sec * sr)))
        self.start_sec = self.pos / sr
        self.stream = sd.OutputStream(samplerate=sr, channels=1, dtype="float32",
                                      callback=self._callback)
        self.stream.start()

    def _callback(self, outdata, frames, _time, _status):
        import sounddevice as sd
        chunk = self.audio[self.pos: self.pos + frames]
        outdata[: len(chunk), 0] = chunk
        outdata[len(chunk):, 0] = 0
        self.pos += len(chunk)
        if len(chunk) < frames:
            raise sd.CallbackStop

    @property
    def active(self) -> bool:
        return self.stream is not None and self.stream.active

    @property
    def position(self) -> float:
        """Секунда запису, яку зараз чути: відправлене в потік мінус затримка виводу."""
        if self.stream is None or not self.sr:
            return 0.0
        t = self.pos / self.sr - (self.stream.latency or 0.0)
        return max(self.start_sec, t)

    @property
    def length(self) -> float:
        return len(self.audio) / self.sr if self.audio is not None and self.sr else 0.0

    def stop(self):
        if self.stream is not None:
            self.stream.abort()
            self.stream.close()
            self.stream = None


_player = Player()


def player() -> Player:
    return _player


def play(audio: np.ndarray, sr: int, start_sec: float = 0.0):
    _player.play(audio, sr, start_sec)


def stop():
    _player.stop()
