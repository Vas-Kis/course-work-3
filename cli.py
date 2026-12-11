"""Обробка аудіофайлу без вікна (для перевірки і для експериментів у курсовій).

  python cli.py запис.wav                    - розпізнати, проаналізувати, зберегти
  python cli.py запис.wav --live             - ще й змоделювати режим «наживо» (шматками)
  python cli.py запис.wav --reference ноти.mid  - порівняти з правильними нотами (mir_eval)
"""
from __future__ import annotations

import argparse
import json
import time

import librosa
import numpy as np


def notes_from_midi(path):
    import pretty_midi
    pm = pretty_midi.PrettyMIDI(path)
    return [(n.start, n.end, n.pitch) for inst in pm.instruments if not inst.is_drum for n in inst.notes]


def evaluate(est, ref):
    """Точність / повнота / F1 за початками нот (допуск 50 мс, стандарт mir_eval)."""
    import mir_eval
    def arr(xs):
        if not xs:
            return np.zeros((0, 2)), np.zeros(0)
        return (np.array([[a, max(b, a + 0.01)] for a, b, _ in xs]),
                np.array([440.0 * 2 ** ((p - 69) / 12) for _, _, p in xs]))
    ri, rp = arr(ref)
    ei, ep = arr(est)
    p, r, f, _ = mir_eval.transcription.precision_recall_f1_overlap(ri, rp, ei, ep, offset_ratio=None)
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3),
            "ref_notes": len(ref), "est_notes": len(est)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--live", action="store_true", help="змоделювати розпізнавання шматками")
    ap.add_argument("--reference", help="MIDI з правильними нотами для оцінки точності")
    ap.add_argument("--sensitivity", default="середня", choices=["висока", "середня", "низька"])
    args = ap.parse_args()

    from improv import storage
    from improv.pipeline import process_file
    from improv.transcriber import LiveTranscriber, get_model

    from improv.transcriber import set_sensitivity
    set_sensitivity(args.sensitivity)
    get_model()
    from improv.audio_import import import_audio
    folder = storage.new_session_dir("cli")
    wav, imp = import_audio(args.audio, folder)
    args.audio = str(wav)
    notes, result, midi_path, json_path, timing = process_file(args.audio, folder, imp["original_file"],
                                                              {"import": imp})
    report = {"import": imp, "timing": timing,
              "analysis": {k: v for k, v in result.items() if k != "chord_sequence"}}

    if args.live:
        y, sr = librosa.load(args.audio, sr=44100, mono=True)
        lt = LiveTranscriber(sr)
        times = []
        while lt.ready(len(y)):
            t = time.perf_counter()
            lt.process(lambda a, b: y[int(a * sr): int(b * sr)])
            times.append(time.perf_counter() - t)
        report["live"] = {"chunks": len(times), "notes": len(lt.notes),
                          "chunk_time_avg_sec": round(float(np.mean(times)), 3) if times else None,
                          "chunk_time_max_sec": round(float(np.max(times)), 3) if times else None,
                          "hop_sec": lt.HOP, "context_sec": lt.CONTEXT}
        live_notes = [(n.start, n.end, n.pitch) for n in lt.notes]
        report["live_vs_full"] = evaluate(live_notes, [(n.start, n.end, n.pitch) for n in notes])

    if args.reference:
        ref = notes_from_midi(args.reference)
        report["full_vs_reference"] = evaluate([(n.start, n.end, n.pitch) for n in notes], ref)
        if args.live:
            report["live_vs_reference"] = evaluate(live_notes, ref)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("Файли збережено в:", folder)


if __name__ == "__main__":
    main()
