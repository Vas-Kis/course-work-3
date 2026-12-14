"""Відсіювання зайвих нот після розпізнавання: тихих фонових звуків і стуку клавіш.

Для кожної ноти рахуються дві ознаки:
  * гучність - рівень звуку на початку ноти (перші ~90 мс), дБ відносно гучних місць запису
    (99-й перцентиль RMS), тож 0 дБ - найгучніше, -20 дБ - у 10 разів тихіше за амплітудою;
  * чистота тону - наскільки на висоті ноти (або на її 2-й чи 3-й гармоніці) спектр (CQT,
    3 біни на півтон) виступає над сусідніми частотами за ±1,3-2 півтони, дБ. Стук клавіші -
    короткий широкосмуговий шум без такого піка, справжня нота фортепіано дає чіткий пік.
Нота відкидається, якщо будь-яка ознака нижча за свій поріг.

Перед цим зливаються повторні спрацювання: модель іноді «вмикає» ту саму ноту ще раз, поки
вона звучить (поріг frame на мить провалюється). Нова нота приєднується до попередньої тієї ж
висоти, якщо одночасно:
  * вона починається не пізніше ніж через MERGE_GAP_SEC після кінця попередньої;
  * мережа майже не бачить на її початку атаки (ймовірність onset нижча за
    MERGE_ONSET_FRACTION від порогу onset);
  * спектр на висоті ноти та її 2-й і 3-й гармоніках у медіані зростає менше ніж на
    MIN_ATTACK_DB.
Справжній повторний удар дає або чітку атаку для мережі, або стрибок енергії, тож не зливається.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

HOP = 256
BINS_PER_SEMITONE = 3
ONSET_WINDOW_SEC = 0.09
TONE_WINDOW_SEC = 0.3
HARMONICS = (0, 12, 19)
MERGE_GAP_SEC = 0.6
MIN_ATTACK_DB = 6.0
MERGE_ONSET_FRACTION = 0.6
ATTACK_BEFORE_FRAMES = (10, 4)
ATTACK_AFTER_FRAMES = (3, 6)

MIN_LOUDNESS_DB = -60.0
MIN_TONE_DB = 0.0

_cache = {"key": None, "cqt_db": None, "rms_db": None}


def set_filter(min_loudness_db: float, min_tone_db: float):
    global MIN_LOUDNESS_DB, MIN_TONE_DB
    MIN_LOUDNESS_DB, MIN_TONE_DB = float(min_loudness_db), float(min_tone_db)


def params() -> dict:
    return {"min_loudness_db": MIN_LOUDNESS_DB, "min_tone_db": MIN_TONE_DB,
            "loudness_ref": "99th percentile RMS", "tone_window_sec": TONE_WINDOW_SEC,
            "merge_gap_sec": MERGE_GAP_SEC, "merge_min_attack_db": MIN_ATTACK_DB,
            "merge_onset_fraction": MERGE_ONSET_FRACTION}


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


def _attack_db(cqt_db, pitch, a):
    """Медіанний приріст спектра на початку ноти: максимум біля початку мінус середнє перед ним.

    Вікна з запасом, бо момент початку ноти модель визначає з похибкою в кілька кадрів.
    """
    b0, b1 = ATTACK_BEFORE_FRAMES
    rises = []
    for h in HARMONICS:
        k = (pitch + h - 21) * BINS_PER_SEMITONE
        if k - 1 < 0 or k + 2 > cqt_db.shape[0]:
            continue
        band = cqt_db[k - 1:k + 2].max(axis=0)
        before = band[max(0, a - b0):max(1, a - b1)].mean()
        after = band[max(0, a - ATTACK_AFTER_FRAMES[0]):a + ATTACK_AFTER_FRAMES[1]].max()
        rises.append(float(after - before))
    return float(np.median(rises)) if rises else None


def merge_repeats(key, audio, sr, notes, onset_of=None, onset_threshold=None):
    """Повертає (ноти, скільки повторних спрацювань приєднано до попередніх нот).

    onset_of(нота) - ймовірність атаки від мережі; нота з помітною атакою
    (не нижчою за MERGE_ONSET_FRACTION * onset_threshold) не зливається.
    """
    cqt_db, _ = _spectra(key, audio, sr)
    fps = sr / HOP
    out, last, merged = [], {}, 0
    for n in sorted(notes, key=lambda n: (n.start, n.pitch)):
        prev = last.get(n.pitch)
        attack = onset_of(n) if onset_of and onset_threshold is not None else None
        if (prev is not None and n.start - out[prev].end <= MERGE_GAP_SEC
                and (attack is None or attack < onset_threshold * MERGE_ONSET_FRACTION)):
            rise = _attack_db(cqt_db, n.pitch, min(int(n.start * fps), cqt_db.shape[1] - 1))
            if rise is not None and rise < MIN_ATTACK_DB:
                p = out[prev]
                out[prev] = replace(p, end=max(p.end, n.end), velocity=max(p.velocity, n.velocity))
                merged += 1
                continue
        last[n.pitch] = len(out)
        out.append(replace(n))
    return out, merged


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
