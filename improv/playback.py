"""Прослуховування: запису і розпізнаних нот (простий синтезований звук)."""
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


def play(audio: np.ndarray, sr: int):
    import sounddevice as sd
    sd.stop()
    sd.play(audio, sr)


def stop():
    import sounddevice as sd
    sd.stop()
