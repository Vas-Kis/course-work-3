"""Імпорт аудіофайлу в сесію: будь-який формат -> recording.wav.

Записи з телефона (MP3) часто мають у кінці службові дані диктофона
(мітки, хвилю для попереднього перегляду), які декодер MP3 вважає битим фреймом
і падає. Тут файл читається маленькими блоками: якщо трапляється помилка,
усе, що вже прочитано, зберігається, а відкинутий хвіст (зазвичай частки секунди)
записується в звіт.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import soundfile as sf

BLOCK = 4096  # кадрів; при помилці втрачається не більше одного блоку (~0,1 с)


def import_audio(src, folder) -> tuple[Path, dict]:
    """Копіює/перетворює src у folder/recording.wav. Повертає (шлях, опис імпорту)."""
    src = Path(src)
    dst = Path(folder) / "recording.wav"
    info = {"original_file": src.name}
    if src.suffix.lower() == ".wav":
        shutil.copy(src, dst)
        return dst, info

    blocks, error = [], None
    with sf.SoundFile(str(src)) as f:
        sr, declared = f.samplerate, f.frames
        try:
            while True:
                b = f.read(BLOCK, dtype="float32", always_2d=True)
                if len(b) == 0:
                    break
                blocks.append(b)
        except Exception as e:  # битий фрейм або «сміття» в кінці файлу
            error = f"{type(e).__name__}: {e}"
    if not blocks:
        raise RuntimeError(f"Не вдалося прочитати жодного фрагмента звуку з {src.name}: {error}")
    audio = np.concatenate(blocks)
    sf.write(str(dst), audio, sr)
    info.update({"decoded_sec": round(len(audio) / sr, 3), "sample_rate": sr})
    if error:
        info["decode_warning"] = error
        if declared and declared > 0:
            info["dropped_tail_sec"] = round(max(0, declared - len(audio)) / sr, 3)
    return dst, info
