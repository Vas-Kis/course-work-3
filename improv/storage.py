"""Збереження сесії: notes.mid (ноти) і analysis.json (ноти + аналіз + опис)."""
from __future__ import annotations

import datetime as _dt
import json
import platform
from importlib import metadata
from pathlib import Path

import pretty_midi

APP_VERSION = "0.1"
SESSIONS_DIR = Path(__file__).resolve().parent.parent / "sessions"


def new_session_dir(prefix: str = "") -> Path:
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    d = SESSIONS_DIR / (f"{prefix}_{stamp}" if prefix else stamp)
    d.mkdir(parents=True, exist_ok=True)
    return d


def notes_to_midi(notes, tempo_bpm=None) -> pretty_midi.PrettyMIDI:
    pm = pretty_midi.PrettyMIDI(initial_tempo=float(tempo_bpm or 120.0))
    piano = pretty_midi.Instrument(program=0, name="Piano")  # 0 = Acoustic Grand Piano
    for n in notes:
        piano.notes.append(pretty_midi.Note(velocity=n.velocity, pitch=n.pitch,
                                            start=n.start, end=max(n.end, n.start + 0.03)))
    pm.instruments.append(piano)
    return pm


def _versions():
    out = {}
    for pkg in ["basic-pitch", "onnxruntime", "music21", "librosa", "PySide6-Essentials",
                "sounddevice", "soundfile", "numpy", "pretty_midi"]:
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            pass
    return out


def save_session(folder: Path, notes, analysis: dict, source: str, sample_rate: int, extra=None):
    folder = Path(folder)
    midi_path = folder / "notes.mid"
    notes_to_midi(notes, analysis.get("tempo_bpm")).write(str(midi_path))
    data = {
        "app": "ImprovCapture",
        "app_version": APP_VERSION,
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "source_audio": source,
        "analysis_sample_rate": sample_rate,
        "system": f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
        "libraries": _versions(),
        "analysis": analysis,
        "notes": [n.to_dict() for n in notes],
    }
    if extra:
        data.update(extra)
    json_path = folder / "analysis.json"
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return midi_path, json_path
