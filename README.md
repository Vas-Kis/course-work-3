# 📘 ImprovCapture

> Десктопний застосунок, який слухає фортепіано через мікрофон, майже наживо показує зіграні ноти, зберігає імпровізацію (WAV, MIDI, JSON) і аналізує її структуру.

Курсова робота «Розробка крос-платформного інструментарію для фіксації та структурного аналізу музичних імпровізацій». Версія прототипу 0.1.

---

## 👤 Автор

- **ПІБ**: Кислянка Василь Васильович
- **Група**: ФЕІ-32
- **Керівник**: Каськун Олег Данилович, *[науковий ступінь, посада]*
- **Дата виконання**: *[дд.мм.2026]*

---

## 📌 Загальна інформація

- **Тип проєкту**: десктопний застосунок (Windows, macOS на Apple Silicon, Linux), працює без інтернету
- **Мова програмування**: Python 3.12
- **Фреймворки / Бібліотеки**: PySide6 (інтерфейс), Basic Pitch 0.4.0 через onnxruntime (розпізнавання нот), music21 і librosa (аналіз), sounddevice і soundfile (звук), tinysoundfont (озвучення нот), pretty_midi, mir_eval (оцінка точності)

---

## 🧠 Опис функціоналу

- 🎙️ Запис гри з мікрофона в WAV, одразу на диск, щоб запис не загубився при збої
- 🎹 Розпізнавання нот майже наживо (шматки по 2 с) і показ на піано-ролі
- 🎯 Після «Стоп» повторне розпізнавання всього запису, точніше і без меж між шматками
- 📂 Імпорт аудіофайлів WAV, FLAC, OGG, MP3, зокрема записів з диктофона телефона
- 🧩 Аналіз: тональність з альтернативами, темп, акорди по долях, найчастіші акорди, фрази, повтори мелодії (зокрема транспоновані)
- 🎚️ Пороги розпізнавання onset і frame (0.10–0.90) повзунками; відкритий запис перерозпізнається без повторного запуску нейромережі; кнопка «Зберегти аналіз» і меню «Останні варіанти»
- 🔊 Прослуховування запису і розпізнаних нот (звук фортепіано з SoundFont), зелена риска відтворення, підсвітка клавіш, два вигляди
- 🔍 Прокрутка і масштаб стрічки нот мишею та клавіатурою
- 💾 Збереження сесії: `recording.wav`, `notes.mid`, `analysis.json`
- 🧪 Режим командного рядка (`cli.py`) для обробки файлу без вікна та оцінки точності щодо еталонного MIDI

---

## 🧱 Опис основних класів / файлів

| Клас / Файл | Призначення |
|---|---|
| `app.py` | Вікно програми (PySide6): бічна панель з групами кнопок, піано-рол, звіт аналізу |
| `cli.py` | Той самий конвеєр без вікна і оцінка точності |
| `improv/recorder.py` | Запис з мікрофона (sounddevice → soundfile) |
| `improv/audio_import.py` | Імпорт аудіофайлу в `recording.wav` сесії, блокове декодування MP3 |
| `improv/transcriber.py` | Basic Pitch (ONNX): живий режим (`LiveTranscriber`), повний прохід, кеш виходу моделі |
| `improv/analysis.py` | Структурний аналіз (music21, librosa) |
| `improv/pianoroll.py` | Піано-рол, клавіатура з підсвіткою, риска відтворення |
| `improv/controls.py` | Панель порогів onset і frame |
| `improv/playback.py` | Відтворення з поточною позицією, звук нот через SoundFont |
| `improv/storage.py` | Збереження MIDI і JSON |
| `improv/pipeline.py` | Повний прохід: розпізнати → проаналізувати → зберегти |
| `tools/make_test_audio.py` | Генерація тестової п'єси з відомими нотами |
| `examples/` | Тестова п'єса: `test_piece.mid` (еталон), `test_piece_piano.wav`, `test_piece_reverb_noise.wav` |
| `soundfonts/` | Фортепіанний SoundFont (.sf2), до git не входить |
| `install_windows.bat`, `install_mac_linux.sh` | Створення віртуального середовища і встановлення бібліотек |
| `run_windows.bat`, `run_mac_linux.sh` | Запуск програми |
| `INSTRUCTION.md` | Покрокове встановлення для користувача без досвіду |

---

## ▶️ Як запустити проєкт "з нуля"

### 1. Встановлення інструментів

- Python 3.12 з python.org (на Windows: Windows installer 64-bit; на macOS: universal2 installer)
- Linux (Ubuntu): `sudo apt install python3.12 python3.12-venv libportaudio2`
- Інтернет потрібен лише для встановлення

### 2. Клонування репозиторію

```bash
git clone *[https://github.com/…/improv_capture.git]*
cd improv_capture
```

### 3. Встановлення залежностей

```bash
# Windows: двічі клацнути або запустити
install_windows.bat

# macOS / Linux
bash install_mac_linux.sh
```

Скрипт створює `.venv`, ставить бібліотеки з `requirements.txt`, а Basic Pitch окремо з `--no-deps`, щоб не тягнути TensorFlow (використовується модель ONNX).

Звук фортепіано для нот (необов'язково):

```bash
.venv\Scripts\python -m pip install --no-deps tinysoundfont==0.3.7     # Windows
.venv/bin/python -m pip install --no-deps tinysoundfont==0.3.7         # macOS / Linux
```

Потім завантажити SoundFont Upright Piano KW з FreePats (CC0) і покласти `.sf2` у `soundfonts/`. Без нього використовується TimGM6mb з pretty_midi, а без tinysoundfont простий синтез.

### 4. Запуск

```bash
run_windows.bat            # Windows
bash run_mac_linux.sh      # macOS / Linux
```

Без вікна, з оцінкою точності на тестовій п'єсі:

```bash
python cli.py examples/test_piece_piano.wav --live --reference examples/test_piece.mid --sensitivity середня
```

---

## 🔌 API приклади

Не застосовується: це десктопний застосунок без мережевого API. Програмний інтерфейс для скриптів дає `cli.py` (див. вище).

---

## 🖱️ Інструкція для користувача

1. **Запис наживо**:
   - вибрати мікрофон зі списку;
   - `● Старт` — почати запис, помаранчеві ноти з'являються із затримкою 2–3 с;
   - `■ Стоп` — за кілька секунд ноти стають синіми (повний прохід), з'являються акорди, смуги повторів і текстовий звіт.
2. **Аудіофайл**:
   - `Імпортувати аудіофайл…` — відкрити WAV, FLAC, OGG або MP3 (без піаніно: `examples/test_piece_piano.wav`);
   - `Відкрити папку аналізу` — папка сесії з `recording.wav`, `notes.mid`, `analysis.json`.
3. **Розпізнавання**:
   - повзунки `onset` (почати з 0.60) і `frame` (почати з 0.40);
   - `Зберегти аналіз` — записати у файли результат з поточними порогами;
   - `Останні варіанти` — повернути пороги одного з трьох останніх розпізнавань.
4. **Відтворення**:
   - `▶ Прослухати запис`, `▶ Прослухати ноти`, `■ Зупинити звук` (пауза);
   - перемикач `Вигляд`: «Ноти їдуть до риски» або «Риска їде по нотах»;
   - клік по піано-ролу переносить місце відтворення; колесо миші, стрілки, PageUp/PageDown, Home/End — рух стрічки; Ctrl + колесо — масштаб.

Детальніше: `INSTRUCTION.md`.

---

## 📷 Приклади / скриншоти

- Головне вікно з бічною панеллю після зміни порогів: `screenshots/main_window.png`
- Група «Відтворення» з лічильником позиції, темна тема: `screenshots/playback_dark_theme.png` (знято до заміни списку чутливості двома повзунками)

![Головне вікно](screenshots/main_window.png)
![Відтворення, темна тема](screenshots/playback_dark_theme.png)

*[Додати знімки з ноутбука автора і за потреби демонстраційне відео.]*

---

## 🧪 Проблеми і рішення

| Проблема | Рішення |
|---|---|
| `pip install basic-pitch` тягне TensorFlow 2.14, несумісний з NumPy 2 | Basic Pitch ставиться з `--no-deps`, модель запускається у форматі ONNX через onnxruntime |
| MP3 з диктофона телефона: декодер падає на службових даних у кінці файлу | `audio_import.py` читає файл блоками по 4096 кадрів і зберігає прочитане; відкинутий хвіст (0,06–0,13 с на тестових записах) записується в `analysis.json` → `import` |
| tinysoundfont тягне PyAudio, який не потрібен | Встановлення з `--no-deps`: звук рендериться в масив і грає через sounddevice |
| Довгі ноти розрізаються або дублюються на межах шматків живого режиму | 1 с контексту перед шматком; нота, що почалася в контексті, подовжує вже знайдену ноту тієї ж висоти |
| Зміна порогів вимагала б повторного запуску нейромережі | Вихід моделі кешується, перераховуються лише пороги й аналіз |
| На Mac з процесором Intel поточні версії бібліотек не встановлюються | Підтримуються лише Mac з процесором Apple і macOS 14+ |

---

## 🧾 Використані джерела / література

- Basic Pitch: Bittner R. M. et al. A Lightweight Instrument-Agnostic Model for Polyphonic Note Transcription and Multipitch Estimation. ICASSP 2022; https://github.com/spotify/basic-pitch
- music21: https://pypi.org/project/music21/
- librosa: https://librosa.org/
- mir_eval: https://mir-eval.readthedocs.io/stable/api/transcription.html
- PySide6 (Qt for Python): https://pypi.org/project/PySide6/
- ONNX Runtime: https://onnxruntime.ai/
- tinysoundfont: https://pypi.org/project/tinysoundfont/
- FreePats, Upright Piano KW: https://freepats.zenvoid.org/
- Датасет MAESTRO: https://magenta.tensorflow.org/datasets/maestro
- Повний список джерел — у звіті курсової роботи

---

## ⚖️ Ліцензія

*[Вказати ліцензію проєкту.]* Використані бібліотеки мають ліцензії MIT, Apache 2.0, BSD і LGPL.
