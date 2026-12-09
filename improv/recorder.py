"""Запис звуку з мікрофона (sounddevice) одразу у WAV-файл і в пам'ять."""
from __future__ import annotations

import queue
import threading

import numpy as np
import sounddevice as sd
import soundfile as sf


def input_devices():
    """Список (номер, назва) пристроїв, що можуть записувати звук."""
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            out.append((i, d["name"]))
    return out


def default_input_device():
    try:
        dev = sd.default.device[0]
        return dev if dev is not None and dev >= 0 else None
    except Exception:
        return None


class Recorder:
    """Записує моно-звук. Колбек sounddevice лише кладе блоки в чергу;
    окремий потік пише їх у файл і в буфер, з якого читає розпізнавач."""

    def __init__(self):
        self.sr = 44100
        self._q: queue.Queue = queue.Queue()
        self._buf = np.zeros(0, dtype=np.float32)
        self._n = 0
        self._lock = threading.Lock()
        self._stream = None
        self._writer = None
        self._file = None
        self.level = 0.0  # гучність останнього блоку (для індикатора)
        self.running = False

    # ---------------------------------------------------------------- керування
    def start(self, wav_path: str, device=None):
        info = sd.query_devices(device, "input")
        self.sr = int(info["default_samplerate"])
        self._buf = np.zeros(self.sr * 60, dtype=np.float32)
        self._n = 0
        self._file = sf.SoundFile(wav_path, "w", samplerate=self.sr, channels=1, subtype="PCM_16")
        self.running = True
        self._writer = threading.Thread(target=self._write_loop, daemon=True)
        self._writer.start()
        self._stream = sd.InputStream(samplerate=self.sr, channels=1, dtype="float32",
                                      device=device, callback=self._callback)
        self._stream.start()

    def stop(self):
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.running = False
        if self._writer is not None:
            self._writer.join()
            self._writer = None
        if self._file is not None:
            self._file.close()
            self._file = None

    # ---------------------------------------------------------------- внутрішнє
    def _callback(self, indata, frames, time_info, status):
        self._q.put(indata[:, 0].copy())

    def _write_loop(self):
        while self.running or not self._q.empty():
            try:
                block = self._q.get(timeout=0.1)
            except queue.Empty:
                continue
            self._file.write(block)
            self.level = float(np.sqrt(np.mean(block ** 2))) if len(block) else 0.0
            with self._lock:
                need = self._n + len(block)
                if need > len(self._buf):  # буфер закінчився - збільшуємо вдвічі
                    bigger = np.zeros(max(need, 2 * len(self._buf)), dtype=np.float32)
                    bigger[: self._n] = self._buf[: self._n]
                    self._buf = bigger
                self._buf[self._n: need] = block
                self._n = need

    # ---------------------------------------------------------------- читання
    @property
    def samples(self) -> int:
        with self._lock:
            return self._n

    @property
    def seconds(self) -> float:
        return self.samples / self.sr

    def audio(self) -> np.ndarray:
        with self._lock:
            return self._buf[: self._n].copy()

    def slice(self, a: float, b: float) -> np.ndarray:
        with self._lock:
            return self._buf[int(a * self.sr): min(self._n, int(b * self.sr))].copy()
