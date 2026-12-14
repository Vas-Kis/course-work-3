"""Розпізнавання нот з аудіо за допомогою Basic Pitch (Spotify), модель ONNX.

Два режими:
  * LiveTranscriber  - майже наживо: аудіо розбивається на шматки по HOP секунд,
    до кожного додається CONTEXT секунд попереднього звуку (щоб модель «чула» початок),
    ноти з одного шматка зшиваються з попередніми.
  * transcribe_file  - повний «другий прохід» по всьому WAV після зупинки запису.
"""
from __future__ import annotations

import logging
import os
import tempfile
import warnings
from dataclasses import dataclass, asdict

import numpy as np
import soundfile as sf

# Basic Pitch друкує попередження про відсутні TensorFlow/CoreML/TFLite - нам потрібен лише ONNX.
logging.getLogger().setLevel(logging.ERROR)
warnings.filterwarnings("ignore", category=UserWarning)

from basic_pitch import build_icassp_2022_model_path, FilenameSuffix  # noqa: E402
from basic_pitch import note_creation as infer  # noqa: E402
from basic_pitch.constants import AUDIO_SAMPLE_RATE, FFT_HOP  # noqa: E402
from basic_pitch.inference import Model, predict, run_inference  # noqa: E402

MODEL_PATH = build_icassp_2022_model_path(FilenameSuffix.onnx)

# Параметри розпізнавання. Чим більші пороги, тим менше зайвих нот, але більше пропущених.
# Стандартні значення Basic Pitch: 0.5 / 0.3. У тестах на синтезованому фортепіано
# 0.6 / 0.4 давали менше зайвих нот, тому це значення за замовчуванням («середня»).
SENSITIVITY = {
    "висока": (0.5, 0.3),
    "середня": (0.6, 0.4),
    "низька": (0.7, 0.5),
}
ONSET_THRESHOLD, FRAME_THRESHOLD = SENSITIVITY["середня"]
MIN_NOTE_MS = 80.0
PIANO_MIN_HZ = 27.5     # A0 - найнижча клавіша фортепіано
PIANO_MAX_HZ = 4186.0   # C8 - найвища клавіша


@dataclass
class Note:
    start: float      # секунди від початку запису
    end: float
    pitch: int        # номер MIDI (60 = до першої октави)
    velocity: int     # 1..127, оцінка гучності

    def to_dict(self):
        return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in asdict(self).items()}


_model = None


def get_model() -> Model:
    """Завантажує модель один раз (це займає кілька секунд)."""
    global _model
    if _model is None:
        _model = Model(MODEL_PATH)
    return _model


def set_sensitivity(name: str):
    global ONSET_THRESHOLD, FRAME_THRESHOLD
    ONSET_THRESHOLD, FRAME_THRESHOLD = SENSITIVITY[name]


def set_thresholds(onset: float, frame: float):
    global ONSET_THRESHOLD, FRAME_THRESHOLD
    ONSET_THRESHOLD, FRAME_THRESHOLD = float(onset), float(frame)


def params() -> dict:
    return {"model": "Basic Pitch ICASSP 2022 (ONNX)", "onset_threshold": ONSET_THRESHOLD,
            "frame_threshold": FRAME_THRESHOLD, "min_note_ms": MIN_NOTE_MS,
            "min_hz": PIANO_MIN_HZ, "max_hz": PIANO_MAX_HZ,
            "live_hop_sec": LiveTranscriber.HOP, "live_context_sec": LiveTranscriber.CONTEXT}


def _events_to_notes(events, offset: float = 0.0) -> list[Note]:
    notes = []
    for ev in events:
        start, end, pitch, amp = float(ev[0]), float(ev[1]), int(ev[2]), float(ev[3])
        vel = int(max(1, min(127, round(amp * 127))))
        notes.append(Note(start + offset, end + offset, pitch, vel))
    return notes


def _predict_path(path: str):
    _, midi, events = predict(
        path,
        get_model(),
        onset_threshold=ONSET_THRESHOLD,
        frame_threshold=FRAME_THRESHOLD,
        minimum_note_length=MIN_NOTE_MS,
        minimum_frequency=PIANO_MIN_HZ,
        maximum_frequency=PIANO_MAX_HZ,
    )
    return midi, events


def transcribe_array(audio: np.ndarray, sr: int, offset: float = 0.0) -> list[Note]:
    """Розпізнає ноти в масиві звуку (моно, float32)."""
    fd, tmp = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        sf.write(tmp, audio, sr)
        _, events = _predict_path(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return _events_to_notes(events, offset)


# Вихід нейромережі для останнього файлу: зміна чутливості міняє лише пороги,
# тож для повторного розпізнавання того самого файлу мережу запускати не треба.
_cache = {"key": None, "output": None}


def _file_key(path: str):
    st = os.stat(path)
    return os.path.abspath(path), st.st_size, st.st_mtime_ns


def _notes_from_output(model_output):
    min_note_len = int(np.round(MIN_NOTE_MS / 1000 * (AUDIO_SAMPLE_RATE / FFT_HOP)))
    midi, events = infer.model_output_to_notes(
        model_output,
        onset_thresh=ONSET_THRESHOLD,
        frame_thresh=FRAME_THRESHOLD,
        min_note_len=min_note_len,
        min_freq=PIANO_MIN_HZ,
        max_freq=PIANO_MAX_HZ,
        multiple_pitch_bends=False,
        melodia_trick=True,
    )
    return midi, events


def transcribe_file(path: str):
    """Повний прохід по файлу. Повертає (список нот, об'єкт pretty_midi, чи взято вихід мережі з кешу)."""
    key = _file_key(path)
    cached = _cache["key"] == key
    if not cached:
        _cache["key"], _cache["output"] = None, None
        _cache["output"] = run_inference(path, get_model())
        _cache["key"] = key
    midi, events = _notes_from_output(_cache["output"])
    notes = sorted(_events_to_notes(events), key=lambda n: (n.start, n.pitch))
    return notes, midi, cached


def onset_peak(note: Note, window_frames: int = 3):
    """Найбільша ймовірність атаки, яку дала мережа для цієї висоти біля початку ноти.

    Нижча за поріг onset означає, що ноту склеєно лише з «тривалого звучання» (frame),
    без розпізнаної атаки. None - якщо виходу мережі в кеші немає.
    """
    out = _cache["output"]
    if out is None:
        return None
    onset = out["onset"]
    a = int(round(note.start * AUDIO_SAMPLE_RATE / FFT_HOP))
    k = note.pitch - 21
    if not 0 <= k < onset.shape[1]:
        return None
    seg = onset[max(0, a - window_frames):a + window_frames + 1, k]
    return float(seg.max()) if seg.size else None


class LiveTranscriber:
    """Зшиває ноти з послідовних шматків.

    Шматок k охоплює [t0 - CONTEXT, t0 + HOP]. Ноти, що почалися в [t0, t0 + HOP),
    вважаються новими. Ноти, що почалися в контексті (раніше t0), - це продовження
    вже знайдених нот: у знайденої ноти тієї ж висоти подовжуємо кінець.
    """

    HOP = 2.0       # секунд нового звуку в кожному шматку
    CONTEXT = 1.0   # секунд попереднього звуку для контексту

    def __init__(self, sr: int):
        self.sr = sr
        self.notes: list[Note] = []
        self.next_t0 = 0.0  # початок наступного ще не розпізнаного шматка

    def ready(self, total_samples: int) -> bool:
        return total_samples >= int((self.next_t0 + self.HOP) * self.sr)

    def process(self, get_slice) -> list[Note]:
        """get_slice(a, b) повертає звук між a і b секундами.
        Обробляє один шматок і повертає нові ноти."""
        t0 = self.next_t0
        t1 = t0 + self.HOP
        a = max(0.0, t0 - self.CONTEXT)
        chunk = get_slice(a, t1)
        found = transcribe_array(chunk, self.sr, offset=a)
        new = []
        for n in found:
            if n.start >= t0 - 0.05:
                new.append(n)
            else:
                self._extend(n, t0)
        self.notes.extend(new)
        self.next_t0 = t1
        return new

    def _extend(self, n: Note, t0: float):
        # шукаємо ноту тієї ж висоти, що звучала до межі шматка
        for old in reversed(self.notes):
            if (old.pitch == n.pitch and old.end >= t0 - 0.3
                    and old.start - 0.3 <= n.start <= old.end + 0.1):
                old.end = max(old.end, n.end)
                return
