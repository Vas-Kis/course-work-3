"""Повна обробка аудіофайлу: розпізнавання + фільтр шуму + аналіз + збереження."""
from __future__ import annotations

import time

import librosa

from . import analysis, noise_filter, storage, transcriber

ANALYSIS_SR = 22050


def analyse_file(wav_path: str, source_name: str | None = None, extra=None):
    """Розпізнає й аналізує, нічого не записуючи. Повертає (ноти, аналіз, час, дані для save)."""
    t = time.perf_counter()
    notes, _, cached = transcriber.transcribe_file(str(wav_path))
    t_tr = time.perf_counter() - t
    audio, sr = librosa.load(str(wav_path), sr=ANALYSIS_SR, mono=True)
    t = time.perf_counter()
    found = len(notes)
    key = transcriber._file_key(str(wav_path))
    notes, merged = noise_filter.merge_repeats(key, audio, sr, notes, transcriber.onset_peak,
                                                 transcriber.ONSET_THRESHOLD)
    notes, quiet, noisy = noise_filter.apply(key, audio, sr, notes)
    t_nf = time.perf_counter() - t
    t = time.perf_counter()
    result = analysis.analyze(notes, audio, sr)
    t_an = time.perf_counter() - t
    timing = {"transcription_sec": round(t_tr, 2), "noise_filter_sec": round(t_nf, 2),
              "analysis_sec": round(t_an, 2), "audio_sec": round(len(audio) / sr, 2),
              "model_output_cached": cached}
    nf = dict(noise_filter.params(), notes_found=found, merged_repeats=merged,
              removed_quiet=quiet, removed_no_tone=noisy)
    ex = {"timing": timing, "transcription_params": transcriber.params(), "noise_filter": nf}
    if extra:
        ex.update(extra)
    return notes, result, timing, (source_name or str(wav_path), sr, ex)


def save(folder, notes, result, save_args):
    """Записує notes.mid і analysis.json. Повертає їхні шляхи."""
    source, sr, ex = save_args
    return storage.save_session(folder, notes, result, source, sr, ex)


def process_file(wav_path: str, folder, source_name: str | None = None, extra=None):
    notes, result, timing, save_args = analyse_file(wav_path, source_name, extra)
    midi_path, json_path = save(folder, notes, result, save_args)
    return notes, result, midi_path, json_path, timing
