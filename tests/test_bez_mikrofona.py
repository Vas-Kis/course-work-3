"""Тести ImprovCapture без мікрофона: однаково запускаються на Windows, Linux і macOS.

Працюють на готових файлах з examples/: розпізнавання, режим «наживо» (шматками),
аналіз, збереження wav/mid/json, імпорт MP3, звук нот і відкриття вікна без екрана.
Звіт про прогін пишеться в tests/results/<система>_<дата>.json, щоб порівняти ОС у курсовій.

Запуск з папки програми:
  Windows:      .venv\\Scripts\\python tests\\test_bez_mikrofona.py
  Linux, macOS: .venv/bin/python tests/test_bez_mikrofona.py
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import platform
import sys
import tempfile
import time
import unittest
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
EXAMPLES = ROOT / "examples"
CLEAN_WAV = EXAMPLES / "test_piece_piano.wav"
NOISY_WAV = EXAMPLES / "test_piece_reverb_noise.wav"
REFERENCE_MID = EXAMPLES / "test_piece.mid"

MIN_F1_FULL = 0.70
MIN_F1_LIVE_VS_FULL = 0.70

REPORT: dict = {}


def _tmp_sessions():
    from improv import storage
    tmp = Path(tempfile.mkdtemp(prefix="improv_test_"))
    storage.SESSIONS_DIR = tmp
    return tmp


class T1Environment(unittest.TestCase):
    def test_libraries_import(self):
        import librosa, mir_eval, music21, numpy, onnxruntime, pretty_midi, soundfile  # noqa: F401
        import basic_pitch  # noqa: F401
        import PySide6.QtWidgets  # noqa: F401
        versions = {}
        for pkg in ["basic-pitch", "onnxruntime", "PySide6-Essentials", "numpy", "librosa",
                    "music21", "pretty_midi", "soundfile", "sounddevice", "tinysoundfont"]:
            try:
                versions[pkg] = metadata.version(pkg)
            except metadata.PackageNotFoundError:
                versions[pkg] = None
        REPORT["libraries"] = versions

    def test_sounddevice_loads_portaudio(self):
        # На Linux потрібен пакет libportaudio2; мікрофон для цього тесту не потрібен.
        import sounddevice as sd
        REPORT["audio_devices_found"] = len(sd.query_devices())

    def test_model_loads(self):
        from improv.transcriber import get_model
        t = time.perf_counter()
        get_model()
        REPORT["model_load_sec"] = round(time.perf_counter() - t, 2)


class T2Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from improv import storage
        from improv.audio_import import import_audio
        from improv.pipeline import process_file
        from improv.transcriber import set_sensitivity
        set_sensitivity("середня")
        _tmp_sessions()
        cls.folder = storage.new_session_dir("test")
        wav, imp = import_audio(CLEAN_WAV, cls.folder)
        t = time.perf_counter()
        cls.notes, cls.result, cls.midi_path, cls.json_path, cls.timing = process_file(
            str(wav), cls.folder, imp["original_file"], {"import": imp})
        cls.total_sec = time.perf_counter() - t
        REPORT["full_pass"] = {"notes": len(cls.notes), "total_sec": round(cls.total_sec, 2),
                               **cls.timing}

    def test_files_saved(self):
        for name in ["recording.wav", "notes.mid", "analysis.json"]:
            p = self.folder / name
            self.assertTrue(p.exists(), f"немає файлу {name}")
            self.assertGreater(p.stat().st_size, 0, f"порожній файл {name}")

    def test_midi_readable(self):
        import pretty_midi
        pm = pretty_midi.PrettyMIDI(str(self.midi_path))
        self.assertEqual(sum(len(i.notes) for i in pm.instruments), len(self.notes))

    def test_json_readable(self):
        data = json.loads(self.json_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["notes"]), len(self.notes))
        self.assertEqual(data["analysis"]["notes_count"], len(self.notes))
        self.assertIn(platform.system(), data["system"])

    def test_analysis_filled(self):
        r = self.result
        self.assertGreater(r["notes_count"], 0)
        self.assertIsNotNone(r.get("key"))
        self.assertTrue(r.get("phrases"))
        REPORT["analysis"] = {k: r.get(k) for k in ["notes_count", "duration_sec", "range", "key",
                                                     "tempo_bpm", "top_chords"]}

    def test_accuracy_against_reference(self):
        from cli import evaluate, notes_from_midi
        score = evaluate([(n.start, n.end, n.pitch) for n in self.notes], notes_from_midi(str(REFERENCE_MID)))
        REPORT["full_vs_reference"] = score
        self.assertGreaterEqual(score["f1"], MIN_F1_FULL)

    def test_live_mode(self):
        import librosa
        from cli import evaluate
        from improv.transcriber import LiveTranscriber
        y, sr = librosa.load(str(CLEAN_WAV), sr=44100, mono=True)
        lt = LiveTranscriber(sr)
        times = []
        while lt.ready(len(y)):
            t = time.perf_counter()
            lt.process(lambda a, b: y[int(a * sr): int(b * sr)])
            times.append(time.perf_counter() - t)
        score = evaluate([(n.start, n.end, n.pitch) for n in lt.notes],
                         [(n.start, n.end, n.pitch) for n in self.notes])
        REPORT["live"] = {"chunks": len(times), "notes": len(lt.notes),
                          "chunk_time_avg_sec": round(sum(times) / len(times), 3),
                          "chunk_time_max_sec": round(max(times), 3),
                          "hop_sec": lt.HOP, "live_vs_full": score}
        self.assertGreaterEqual(score["f1"], MIN_F1_LIVE_VS_FULL)
        # Шматок має розпізнаватися швидше, ніж звучить, інакше «наживо» відставатиме.
        self.assertLess(max(times), lt.HOP)


class T3OtherInputs(unittest.TestCase):
    def test_noisy_file(self):
        from improv import storage
        from improv.pipeline import process_file
        _tmp_sessions()
        folder = storage.new_session_dir("noisy")
        notes, result, *_ = process_file(str(NOISY_WAV), folder, NOISY_WAV.name)
        REPORT["noisy_file_notes"] = len(notes)
        self.assertGreater(len(notes), 0)

    def test_mp3_import(self):
        import soundfile as sf
        from improv.audio_import import import_audio
        tmp = Path(tempfile.mkdtemp(prefix="improv_mp3_"))
        mp3 = tmp / "phone.mp3"
        audio, sr = sf.read(str(CLEAN_WAV), dtype="float32")
        try:
            sf.write(str(mp3), audio[: sr * 5], sr, format="MP3")
        except Exception as e:
            self.skipTest(f"ця збірка libsndfile не пише MP3: {e}")
        wav, info = import_audio(mp3, tmp)
        self.assertTrue(wav.exists())
        self.assertGreater(info["decoded_sec"], 4.5)
        REPORT["mp3_import"] = info


class T4PlaybackAndWindow(unittest.TestCase):
    def test_render_notes_sound(self):
        from improv.playback import render_piano
        from improv.transcriber import Note
        notes = [Note(0.0, 0.5, 60, 90), Note(0.5, 1.0, 64, 90), Note(1.0, 1.5, 67, 90)]
        audio, sr, source = render_piano(notes)
        self.assertGreater(len(audio), sr)
        self.assertGreater(float(abs(audio).max()), 0.0)
        REPORT["notes_sound_source"] = source

    def test_window_opens_offscreen(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _tmp_sessions()
        import app as app_module
        qapp = QApplication.instance() or QApplication([])
        w = app_module.MainWindow()
        w.show()
        qapp.processEvents()
        self.assertTrue(w.isVisible())
        REPORT["qt_platform"] = qapp.platformName()
        w.close()
        qapp.processEvents()


def main():
    REPORT["system"] = {"os": platform.system(), "release": platform.release(),
                        "version": platform.version(), "machine": platform.machine(),
                        "python": platform.python_version()}
    REPORT["started"] = _dt.datetime.now().isoformat(timespec="seconds")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
    REPORT["tests_run"] = result.testsRun
    REPORT["failures"] = [f"{t.id()}: {tb.strip().splitlines()[-1]}" for t, tb in result.failures + result.errors]
    REPORT["skipped"] = [f"{t.id()}: {why}" for t, why in result.skipped]
    REPORT["ok"] = result.wasSuccessful()
    out_dir = ROOT / "tests" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out = out_dir / f"{platform.system().lower()}_{stamp}.json"
    out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")
    print()
    print("УСЕ ДОБРЕ" if result.wasSuccessful() else "Є ПОМИЛКИ (див. FAIL/ERROR вище)")
    print("Звіт:", out)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
