"""Простий структурний аналіз розпізнаних нот.

* тональність      - music21, алгоритм Крумгансла-Шмуклера (stream.analyze('key'))
* темп і долі      - librosa.beat.beat_track по аудіо
* найчастіші акорди - ноти групуються по долях, набір звуків називає music21
* повтори          - однакові послідовності інтервалів верхнього голосу (мелодії),
                     тобто мотив знаходиться навіть якщо його зіграно від іншої ноти
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from music21 import chord, harmony, note, pitch, stream


def note_name(midi_pitch: int) -> str:
    """60 -> "C4"; бемолі пишемо як "b" (music21 пише їх як "-")."""
    p = pitch.Pitch(midi=midi_pitch)
    return p.name.replace("-", "b") + str(p.octave)


# ---------------------------------------------------------------- тональність
def estimate_key(notes):
    if len(notes) < 8:
        return None
    s = stream.Stream()
    for n in notes:
        dur = max(0.05, n.end - n.start)
        s.insert(n.start, note.Note(n.pitch, quarterLength=dur))
    k = s.analyze("key")
    alts = [str(a) for a in k.alternateInterpretations[:2]]
    return {
        "key": f"{k.tonic.name} {'мажор' if k.mode == 'major' else 'мінор'}",
        "music21": str(k),
        "confidence": round(float(k.correlationCoefficient), 3),
        "alternatives": alts,
    }


# ---------------------------------------------------------------- темп
def estimate_tempo(audio: np.ndarray, sr: int):
    import librosa
    if audio is None or len(audio) < sr * 4:
        return None, []
    y = audio.astype(np.float32)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    tempo = float(np.atleast_1d(tempo)[0])
    beats = [float(b) for b in beats]
    if tempo <= 0 or len(beats) < 4:
        return None, beats
    return round(tempo, 1), beats


# ---------------------------------------------------------------- акорди
def _segments(notes, beats, total):
    if len(beats) >= 4:
        edges = list(beats)
        if edges[0] > 0:
            edges = [0.0] + edges
        edges.append(max(total, edges[-1] + 0.5))
    else:  # долі не знайдено - рівні відрізки по 0.5 с
        edges = list(np.arange(0.0, total + 0.5, 0.5))
    return list(zip(edges[:-1], edges[1:]))


def chord_sequence(notes, beats, total):
    """Повертає список (початок, кінець, назва акорду) по долях.
    Ноти мелодії (верхній голос) мають меншу вагу, ніж супровід, бо часто це
    прохідні звуки, а не звуки акорду."""
    seq = []
    mel = {id(n) for n in melody(notes)}
    for a, b in _segments(notes, beats, total):
        weight = defaultdict(float)
        for n in notes:
            ov = min(b, n.end) - max(a, n.start)
            if ov > 0.3 * (b - a):
                weight[n.pitch % 12] += ov * n.velocity * (0.4 if id(n) in mel else 1.0)
        if len(weight) < 3:
            continue
        ranked = sorted(weight.items(), key=lambda x: -x[1])
        if len(ranked) >= 4 and ranked[3][1] < 0.6 * ranked[2][1]:
            ranked = ranked[:3]  # четвертий звук слабкий - вважаємо тризвуком
        pcs = {pc for pc, _ in ranked[:4]}
        lowest = {}
        for n in notes:  # для кожного звуку беремо найнижчу зіграну ноту (щоб знати бас)
            if n.pitch % 12 in pcs and min(b, n.end) - max(a, n.start) > 0.3 * (b - a):
                lowest[n.pitch % 12] = min(lowest.get(n.pitch % 12, 999), n.pitch)
        c = chord.Chord(sorted(lowest.values()))
        name = harmony.chordSymbolFigureFromChord(c)
        if not name or "Cannot" in name:  # не терцієвий акорд - просто перелік звуків
            name = "[" + " ".join(x.replace("-", "b") for x in c.pitchNames) + "]"
        if seq and seq[-1][2] == name and abs(seq[-1][1] - a) < 1e-6:
            seq[-1] = (seq[-1][0], b, name)
        else:
            seq.append((a, b, name))
    return seq


def top_chords(seq, n=5):
    """Рахуємо без урахування обернення: «C/E» і «C» - той самий акорд C."""
    count = Counter(name.split("/")[0] for _, _, name in seq)
    dur = defaultdict(float)
    for a, b, name in seq:
        dur[name.split("/")[0]] += b - a
    return [{"chord": name, "times": c, "seconds": round(dur[name], 1)}
            for name, c in count.most_common(n)]


# ---------------------------------------------------------------- мелодія і повтори
def melody(notes, group=0.08):
    """Верхній голос (алгоритм «skyline»): нота потрапляє в мелодію, якщо в момент
    її початку не звучить вища нота; з майже одночасних нот береться найвища."""
    ns = sorted(notes, key=lambda x: (x.start, -x.pitch))
    out = []
    for n in ns:
        if out and n.start - out[-1].start < group:
            continue  # та сама «вертикаль», вища нота вже взята
        if any(m.pitch > n.pitch and m.start < n.start - group and m.end > n.start + 0.05
               for m in out[-4:]):
            continue  # під утримуваною вищою нотою - це супровід
        out.append(n)
    return out


def repeated_fragments(notes, min_len=5, max_results=5):
    """Шукає мотиви (не коротші за min_len нот мелодії), що звучать хоча б двічі.

    Порівнюються інтервали між сусідніми нотами, тож повтор, зіграний від іншої
    ноти (транспозиція), теж знаходиться. Пошук іде по «діагоналях» матриці
    самоподібності: для кожного зсуву d шукаються найдовші відрізки, де
    інтервали збігаються.
    """
    mel = melody(notes)
    pitches = np.array([n.pitch for n in mel])
    if len(pitches) < 2 * min_len:
        return []
    iv = np.diff(pitches)
    k = min_len - 1
    found = defaultdict(set)  # шаблон інтервалів -> множина початків
    for d in range(k, len(iv)):
        eq = np.concatenate([[False], iv[:-d] == iv[d:], [False]])
        edges = np.flatnonzero(np.diff(eq.astype(int)))
        for a, b in zip(edges[::2], edges[1::2]):
            if b - a < k:
                continue
            pat = tuple(int(x) for x in iv[a:b])
            if all(x == 0 for x in pat):
                continue
            found[pat] |= {int(a), int(a + d)}
    # для шаблону рахуємо лише повтори, що не накладаються
    cands = []
    for pat, starts in found.items():
        L = len(pat) + 1
        keep = []
        for st in sorted(starts):
            if not keep or st >= keep[-1] + L:
                keep.append(st)
        if len(keep) >= 2:
            cands.append((pat, keep))
    cands.sort(key=lambda c: (-(len(c[0]) + 1) * len(c[1]), c[1][0]))
    results, covered = [], set()
    for pat, keep in cands:
        L = len(pat) + 1
        cells = {i for st in keep for i in range(st, st + L)}
        if len(cells & covered) > 0.5 * len(cells):
            continue  # здебільшого вже показано в іншому мотиві
        covered |= cells
        results.append({
            "length_notes": L,
            "count": len(keep),
            "intervals": list(pat),
            "first_notes": [note_name(int(p)) for p in pitches[keep[0]:keep[0] + L]],
            "start_times": [round(mel[st].start, 2) for st in keep],
            "end_times": [round(mel[st + L - 1].end, 2) for st in keep],
        })
        if len(results) >= max_results:
            break
    return results


# ---------------------------------------------------------------- фрази
def phrases(notes, gap=0.4):
    """Ділить гру на фрази там, де всі ноти замовкли щонайменше на gap секунд."""
    out = []
    for n in sorted(notes, key=lambda x: x.start):
        if out and n.start - out[-1][1] < gap:
            out[-1][1] = max(out[-1][1], n.end)
            out[-1][2] += 1
        else:
            out.append([n.start, n.end, 1])
    return [{"start": round(a, 2), "end": round(b, 2), "notes": c} for a, b, c in out]


# ---------------------------------------------------------------- усе разом
def analyze(notes, audio=None, sr=None):
    if not notes:
        return {"notes_count": 0, "message": "Нот не знайдено"}
    total = max(n.end for n in notes)
    tempo, beats = estimate_tempo(audio, sr) if audio is not None else (None, [])
    seq = chord_sequence(notes, beats, total)
    low = min(n.pitch for n in notes)
    high = max(n.pitch for n in notes)
    return {
        "notes_count": len(notes),
        "duration_sec": round(total, 2),
        "notes_per_sec": round(len(notes) / total, 2) if total else 0,
        "range": [note_name(low), note_name(high)],
        "key": estimate_key(notes),
        "tempo_bpm": tempo,
        "beats_found": len(beats),
        "top_chords": top_chords(seq),
        "chord_sequence": [{"start": round(a, 2), "end": round(b, 2), "chord": c} for a, b, c in seq],
        "phrases": phrases(notes),
        "repeated_fragments": repeated_fragments(notes),
    }
