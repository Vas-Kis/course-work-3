"""Повна обробка аудіофайлу: розпізнавання + аналіз + збереження."""
from __future__ import annotations

import time

import librosa

from . import analysis, storage, transcriber

ANALYSIS_SR = 22050


def process_file(wav_path: str, folder, source_name: str | None = None, extra=None):
    t = time.perf_counter()
    notes, _, cached = transcriber.transcribe_file(str(wav_path))
    t_tr = time.perf_counter() - t
    audio, sr = librosa.load(str(wav_path), sr=ANALYSIS_SR, mono=True)
    t = time.perf_counter()
    result = analysis.analyze(notes, audio, sr)
    t_an = time.perf_counter() - t
    timing = {"transcription_sec": round(t_tr, 2), "analysis_sec": round(t_an, 2),
              "audio_sec": round(len(audio) / sr, 2), "model_output_cached": cached}
    ex = {"timing": timing, "transcription_params": transcriber.params()}
    if extra:
        ex.update(extra)
    midi_path, json_path = storage.save_session(folder, notes, result, source_name or str(wav_path), sr, ex)
    return notes, result, midi_path, json_path, timing
