"""Створює штучний тестовий приклад: test_piece.mid (правильні ноти) і test_piece_sine.wav (простий синтезований звук).
У п'єсі: ліва рука грає акорди C - Am - F - G, права - мотив, що повторюється (і раз у транспозиції).

  python tools/make_test_audio.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import soundfile as sf  # noqa: E402

from improv.playback import synthesize, SYNTH_SR  # noqa: E402
from improv.storage import notes_to_midi  # noqa: E402
from improv.transcriber import Note  # noqa: E402

BEAT = 0.5  # 120 ударів/хв
chords = [[48, 52, 55], [45, 48, 52], [41, 45, 48], [43, 47, 50]]  # C Am F G
motif = [72, 74, 76, 79, 76, 74, 72, 71]       # 8 нот по пів долі
motif_up = [p + 5 for p in motif]                 # той самий мотив на кварту вище
other = [76, 77, 79, 81, 79, 77, 76, 74]

notes = []
for bar in range(8):
    t0 = bar * 4 * BEAT
    for p in chords[bar % 4]:
        notes.append(Note(t0, t0 + 4 * BEAT - 0.05, p, 70))
    line = [motif, other, motif, motif_up, motif, other, motif, other][bar]
    for i, p in enumerate(line):
        s = t0 + i * (4 * BEAT / 8)
        notes.append(Note(s, s + 4 * BEAT / 8 - 0.02, p, 90))

out = Path(__file__).resolve().parent.parent / "examples"
out.mkdir(exist_ok=True)
notes_to_midi(notes, 120).write(str(out / "test_piece.mid"))
sf.write(out / "test_piece_sine.wav", synthesize(notes), SYNTH_SR)
print("Створено:", out / "test_piece_sine.wav", "і", out / "test_piece.mid")
