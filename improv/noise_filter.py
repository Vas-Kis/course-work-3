"""Відсіювання зайвих нот після розпізнавання: тихих фонових звуків і стуку клавіш.

Для кожної ноти рахуються дві ознаки:
  * гучність - рівень звуку на початку ноти (перші ~90 мс), дБ відносно гучних місць запису
    (99-й перцентиль RMS), тож 0 дБ - найгучніше, -20 дБ - у 10 разів тихіше за амплітудою;
  * чистота тону - наскільки на висоті ноти (або на її 2-й чи 3-й гармоніці) спектр (CQT,
    3 біни на півтон) виступає над сусідніми частотами за ±1,3-2 півтони, дБ. Стук клавіші -
    короткий широкосмуговий шум без такого піка, справжня нота фортепіано дає чіткий пік.
Нота відкидається, якщо будь-яка ознака нижча за свій поріг.
"""
from __future__ import annotations

import numpy as np

HOP = 256
BINS_PER_SEMITONE = 3
ONSET_WINDOW_SEC = 0.09
TONE_WINDOW_SEC = 0.3
HARMONICS = (0, 12, 19)

MIN_LOUDNESS_DB = -60.0
MIN_TONE_DB = 0.0

_cache = {"key": None, "cqt_db": None, "rms_db": None}


def set_filter(min_loudness_db: float, min_tone_db: float):
    global MIN_LOUDNESS_DB, MIN_TONE_DB
    MIN_LOUDNESS_DB, MIN_TONE_DB = float(min_loudness_db), float(min_tone_db)


def params() -> dict:
    return {"min_loudness_db": MIN_LOUDNESS_DB, "min_tone_db": MIN_TONE_DB,
            "loudness_ref": "99th percentile RMS", "tone_window_sec": TONE_WINDOW_SEC}


def _spectra(key, audio, sr):
    import librosa
    if _cache["key"] != key:
        _cache["key"] = None
        cqt = np.abs(librosa.cqt(audio, sr=sr, hop_length=HOP, fmin=librosa.note_to_hz("A0"),
                                 n_bins=88 * BINS_PER_SEMITONE, bins_per_octave=12 * BINS_PER_SEMITONE))
        rms = librosa.feature.rms(y=audio, frame_length=1024, hop_length=HOP)[0]
        _cache["cqt_db"] = librosa.amplitude_to_db(cqt, ref=np.max)
        _cache["rms_db"] = librosa.amplitude_to_db(rms, ref=max(float(np.percentile(rms, 99)), 1e-10))
        _cache["key"] = key
    return _cache["cqt_db"], _cache["rms_db"]


def _tone_db(cqt_db, pitch, a, b):
    seg = cqt_db[:, a:b]
    best = None
    for h in HARMONICS:
        k = (pitch + h - 21) * BINS_PER_SEMITONE
        if k - 6 < 0 or k + 7 > seg.shape[0]:
            continue
        peak = seg[k - 1:k + 2].max(axis=0)
        around = np.concatenate([seg[k - 6:k - 3], seg[k + 4:k + 7]]).mean(axis=0)
        v = float(np.median(peak - around))
        best = v if best is None else max(best, v)
    return best


def features(key, audio, sr, notes):
    """Список (гучність дБ, чистота тону дБ або None) для кожної ноти."""
    cqt_db, rms_db = _spectra(key, audio, sr)
    fps = sr / HOP
    out = []
    for n in notes:
        a = min(int(n.start * fps), len(rms_db) - 1)
        loud = float(rms_db[a:a + max(1, int(ONSET_WINDOW_SEC * fps))].max())
        b = max(a + 2, int(min(n.end, n.start + TONE_WINDOW_SEC) * fps))
        out.append((loud, _tone_db(cqt_db, n.pitch, a, b)))
    return out


def apply(key, audio, sr, notes):
    """Повертає (залишені ноти, скільки відкинуто через гучність, через чистоту тону)."""
    kept, quiet, noisy = [], 0, 0
    for n, (loud, tone) in zip(notes, features(key, audio, sr, notes)):
        if loud < MIN_LOUDNESS_DB:
            quiet += 1
        elif tone is not None and tone < MIN_TONE_DB:
            noisy += 1
        else:
            kept.append(n)
    return kept, quiet, noisy
