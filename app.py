"""ImprovCapture - запис і аналіз фортепіанних імпровізацій.

Запуск:  python app.py
"""
from __future__ import annotations

import sys
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QPushButton, QScrollArea,
                               QSplitter, QTextEdit, QVBoxLayout, QWidget)

from improv import playback, storage
from improv.pianoroll import FRAG_COLORS, Keyboard, PianoRoll
from improv.recorder import Recorder, default_input_device, input_devices


FOLLOW_X = 90                # на скільки пікселів від лівого краю стоїть нерухома риска
MODES = ["Ноти їдуть до риски", "Риска їде по нотах"]


def fmt_time(t):
    t = int(max(0.0, t))
    return f"{t // 60}:{t % 60:02d}"


DEFAULT_FILTER = (-30.0, 6.0)   # мінімальна гучність, дБ; мінімальна чистота тону, дБ


def used_values(save_args):
    """Значення повзунків, з якими насправді отримано результат (беруться з опису аналізу)."""
    ex = save_args[2]
    tp, nf = ex["transcription_params"], ex["noise_filter"]
    return (tp["onset_threshold"], tp["frame_threshold"], nf["min_loudness_db"], nf["min_tone_db"])


class Bridge(QObject):
    """Сигнали з фонових потоків у вікно (Qt вимагає міняти інтерфейс лише з головного потоку)."""
    live_notes = Signal(list)
    finished = Signal(object)   # (notes, result, folder, timing) або Exception
    status = Signal(str)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ImprovCapture - запис і аналіз імпровізацій")
        self.resize(1300, 880)
        self.bridge = Bridge()
        self.bridge.live_notes.connect(self.on_live_notes)
        self.bridge.finished.connect(self.on_finished)
        self.bridge.status.connect(lambda s: self.statusBar().showMessage(s))

        self.recorder = Recorder()
        self.folder: Path | None = None
        self.wav_path: Path | None = None
        self.notes = []
        self.live_thread = None
        self.busy = False
        self.cursor = 0.0
        self.play_src = None
        self.playing = False
        self.last_pass = None
        self.reanalysis = False
        self.notes_audio = None
        self.manual_until = 0.0

        # верхній рядок: мікрофон, кнопки
        self.device_box = QComboBox()
        for idx, name in input_devices():
            self.device_box.addItem(f"{idx}: {name}", idx)
        dflt = default_input_device()
        if dflt is not None:
            i = self.device_box.findData(dflt)
            if i >= 0:
                self.device_box.setCurrentIndex(i)
        from improv.controls import ThresholdPanel
        from improv.transcriber import SENSITIVITY
        self.thresholds = ThresholdPanel(*SENSITIVITY["середня"], *DEFAULT_FILTER)
        self.thresholds.changed.connect(self.on_sensitivity_changed)
        self.reanalysis_timer = QTimer(self)
        self.reanalysis_timer.setSingleShot(True)
        self.reanalysis_timer.setInterval(400)
        self.reanalysis_timer.timeout.connect(self.reanalyse)
        self.reanalysis_pending = False
        self.history = []
        self.history_box = QComboBox()
        self.history_box.setToolTip("Три останні розпізнавання цього запису:\n"
                                    "час · onset/frame/гучність/чистота тону · кількість нот.\n"
                                    "✓ - варіант, збережений у файли. Виберіть рядок, щоб повернути ці пороги.")
        self.history_box.activated.connect(self.on_history_chosen)
        self.save_btn = QPushButton("Зберегти аналіз")
        self.save_btn.setToolTip("Записати notes.mid і analysis.json з поточними порогами в папку аналізу")
        self.save_btn.clicked.connect(self.save_analysis)
        self.current = None
        self.unsaved = False
        self.saved_params = None
        self.rec_btn = QPushButton("●  Старт")
        self.rec_btn.setMinimumHeight(36)
        self.rec_btn.clicked.connect(self.toggle_record)
        self.open_btn = QPushButton("Імпортувати аудіофайл…")
        self.open_btn.clicked.connect(self.open_file)
        self.total_sec = 0.0
        self.time_lbl = QLabel("0:00/0:00")
        self.time_lbl.setAlignment(Qt.AlignCenter)
        self.time_lbl.setToolTip("Момент під рискою / тривалість усього запису")
        f = self.time_lbl.font()
        f.setPointSizeF(f.pointSizeF() * 1.6)
        self.time_lbl.setFont(f)

        # прослуховування, папка, вигляд
        self.play_audio_btn = QPushButton("▶ Прослухати запис")
        self.play_notes_btn = QPushButton("▶ Прослухати ноти")
        self.stop_play_btn = QPushButton("■ Зупинити звук")
        self.folder_btn = QPushButton("Відкрити папку аналізу")
        self.play_audio_btn.clicked.connect(self.play_audio)
        self.play_notes_btn.clicked.connect(self.play_notes)
        self.stop_play_btn.clicked.connect(self.stop_playback)
        self.mode_box = QComboBox()
        self.mode_box.addItems(MODES)
        self.mode_box.setToolTip("Як показувати місце, яке зараз звучить.\n"
                                 "Клік по піано-ролу переносить туди початок відтворення.")
        self.mode_box.currentIndexChanged.connect(self.on_mode_changed)
        self.folder_btn.clicked.connect(self.open_folder)
        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 6, 0)
        live = QGroupBox("Запис наживо")
        g = QVBoxLayout(live)
        g.addWidget(QLabel("Мікрофон:"))
        g.addWidget(self.device_box)
        self.rec_btn.setMinimumHeight(40)
        g.addWidget(self.rec_btn)
        files = QGroupBox("Аудіофайл")
        g = QVBoxLayout(files)
        g.addWidget(self.open_btn)
        g.addWidget(self.folder_btn)
        recog = QGroupBox("Розпізнавання")
        g = QVBoxLayout(recog)
        g.addWidget(self.thresholds)
        g.addWidget(QLabel("Останні варіанти:"))
        g.addWidget(self.history_box)
        g.addWidget(self.save_btn)
        play = QGroupBox("Відтворення")
        g = QVBoxLayout(play)
        g.addWidget(self.time_lbl)
        for b in (self.play_audio_btn, self.play_notes_btn, self.stop_play_btn):
            g.addWidget(b)
        g.addWidget(QLabel("Вигляд:"))
        g.addWidget(self.mode_box)
        for box in (live, files, recog, play):
            side.addWidget(box)
        side.addStretch(1)
        side_box = QWidget()
        side_box.setLayout(side)
        side_scroll = QScrollArea()
        side_scroll.setWidget(side_box)
        side_scroll.setWidgetResizable(True)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_scroll.setFrameShape(QScrollArea.NoFrame)
        for box in (self.device_box, self.history_box, self.mode_box):
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(12)
        bar_w = side_scroll.verticalScrollBar().sizeHint().width()
        side_scroll.setMinimumWidth(side_box.minimumSizeHint().width() + bar_w)
        self.side_scroll = side_scroll

        # піано-рол
        self.roll = PianoRoll()
        self.roll.seek.connect(self.on_seek)
        self.roll.panned.connect(self.on_panned)
        self.keys = Keyboard()
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.roll)
        self.roll.attach(self.scroll)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(self.roll.height() + 20)
        roll_row = QHBoxLayout()
        roll_row.setSpacing(0)
        roll_row.addWidget(self.keys, 0, Qt.AlignTop)
        roll_row.addWidget(self.scroll, 1)
        roll_box = QWidget()
        roll_box.setLayout(roll_row)

        # панель аналізу
        self.report = QTextEdit()
        self.report.setReadOnly(True)
        self.report.setMinimumHeight(180)
        self.report.setHtml("<p>Натисніть <b>Старт</b> і грайте. Ноти з'являтимуться із затримкою "
                            "2-3 секунди (помаранчеві). Після <b>Стоп</b> запис буде розпізнано ще раз, "
                            "точніше (сині ноти), і з'явиться аналіз.</p>")

        split = QSplitter(Qt.Vertical)
        split.addWidget(roll_box)
        split.addWidget(self.report)
        split.setStretchFactor(1, 1)

        self.main_split = QSplitter(Qt.Horizontal)
        self.main_split.addWidget(side_scroll)
        self.main_split.addWidget(split)
        self.main_split.setCollapsible(0, False)
        self.main_split.setCollapsible(1, False)
        self.main_split.setStretchFactor(1, 1)
        self.main_split.setHandleWidth(6)
        self.main_split.handle(1).setToolTip("Потягніть, щоб змінити ширину панелі")
        side_w = max(side_scroll.minimumWidth(), 300)
        self.main_split.setSizes([side_w, 1300 - side_w])
        state = QSettings("ImprovCapture", "ImprovCapture").value("side_split")
        if state is not None:
            self.main_split.restoreState(state)
        lay = QHBoxLayout()
        lay.addWidget(self.main_split)
        central = QWidget()
        central.setLayout(lay)
        self.setCentralWidget(central)

        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.play_timer = QTimer(self)
        self.play_timer.setInterval(30)
        self.play_timer.timeout.connect(self.play_tick)
        self.seek_timer = QTimer(self)
        self.seek_timer.setSingleShot(True)
        self.seek_timer.setInterval(150)
        self.seek_timer.timeout.connect(lambda: self.on_seek(self.cursor))
        self.update_buttons()
        self.statusBar().showMessage("Завантажую модель розпізнавання…")
        threading.Thread(target=self.preload, daemon=True).start()

    def preload(self):
        from improv.transcriber import get_model
        get_model()
        self.bridge.status.emit("Готово. Сесії зберігаються в: " + str(storage.SESSIONS_DIR))

    def toggle_record(self):
        if self.recorder.running:
            self.stop_record()
        else:
            self.start_record()

    def apply_sensitivity(self):
        from improv.noise_filter import set_filter
        from improv.transcriber import set_thresholds
        onset, frame, loudness, tone = self.thresholds.values()
        set_thresholds(onset, frame)
        set_filter(loudness, tone)

    def start_record(self):
        self.stop_playback(reset=True)
        self.apply_sensitivity()
        self.folder = storage.new_session_dir()
        self.wav_path = self.folder / "recording.wav"
        try:
            self.recorder.start(str(self.wav_path), self.device_box.currentData())
        except Exception as e:
            QMessageBox.critical(self, "Мікрофон", f"Не вдалося відкрити мікрофон:\n{e}")
            return
        self.notes = []
        self.roll.clear()
        self.rec_btn.setText("■  Стоп")
        self.report.setHtml("<p><b>Іде запис…</b></p>")
        self.timer.start()
        self.live_thread = threading.Thread(target=self.live_loop, daemon=True)
        self.live_thread.start()
        self.update_buttons()

    def live_loop(self):
        """Фоновий потік: щойно набралося 2 с нового звуку - розпізнаємо шматок."""
        from improv.transcriber import LiveTranscriber, get_model
        try:
            get_model()
            lt = LiveTranscriber(self.recorder.sr)
            while self.recorder.running:
                if lt.ready(self.recorder.samples):
                    t = time.perf_counter()
                    new = lt.process(self.recorder.slice)
                    dt = time.perf_counter() - t
                    self.bridge.live_notes.emit(new)
                    self.bridge.status.emit(f"Наживо: шматок {lt.next_t0 - lt.HOP:.0f}-{lt.next_t0:.0f} с "
                                            f"розпізнано за {dt:.2f} с, нот усього: {len(lt.notes)}")
                else:
                    time.sleep(0.05)
        except Exception as e:
            traceback.print_exc()
            self.bridge.status.emit(f"Помилка розпізнавання наживо: {e}")

    def stop_record(self):
        self.timer.stop()
        self.recorder.stop()
        if self.live_thread:
            self.live_thread.join(timeout=10)
        self.rec_btn.setText("●  Старт")
        self.run_full_pass(self.wav_path, self.folder, "recording.wav",
                           extra={"recording_sample_rate": self.recorder.sr,
                                  "live_notes_count": len(self.notes)})

    def tick(self):
        t = self.recorder.seconds
        self.time_lbl.setText(f"{fmt_time(t)}/{fmt_time(t)}")
        self.roll.set_now(t)
        bar = self.scroll.horizontalScrollBar()
        bar.setValue(max(0, self.roll.x_of(t) - self.scroll.viewport().width() + 100))

    def on_live_notes(self, new):
        self.notes.extend(new)
        self.roll.add_notes(new)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Аудіофайл", "",
                                              "Аудіо (*.wav *.flac *.ogg *.mp3);;Усі файли (*)")
        if not path:
            return
        self.stop_playback(reset=True)
        self.apply_sensitivity()
        src = Path(path)
        self.folder = storage.new_session_dir(src.stem)
        try:
            from improv.audio_import import import_audio
            self.wav_path, imp = import_audio(src, self.folder)
        except Exception as e:
            traceback.print_exc()
            self.report.setHtml(f"<p style='color:red'>Не вдалося відкрити файл: {e}</p>")
            return
        if imp.get("decode_warning"):
            self.statusBar().showMessage(
                f"Увага: кінець файлу пошкоджений, відкинуто {imp.get('dropped_tail_sec', '?')} с")
        self.roll.clear()
        self.run_full_pass(self.wav_path, self.folder, src.name, {"import": imp})

    def on_sensitivity_changed(self):
        """Уже розпізнаний запис розпізнається заново з новими порогами (вихід мережі береться з кешу).

        Повзунок шле багато змін поспіль, тож перерахунок стартує через 0,4 с після останньої.
        """
        if self.last_pass is None or self.recorder.running:
            return
        self.reanalysis_timer.start()

    def reanalyse(self):
        if self.busy:
            self.reanalysis_pending = True
            return
        self.stop_playback()
        self.apply_sensitivity()
        self.reanalysis = True
        self.run_full_pass(*self.last_pass)

    def on_history_chosen(self, i):
        if 0 <= i < len(self.history):
            h = self.history[i]
            self.thresholds.set_values(*h["values"])
            self.reanalysis_timer.stop()
            self.reanalyse()

    def remember(self, result, values):
        entry = {"values": values, "notes": result.get("notes_count", 0), "time": time.strftime("%H:%M")}
        self.history = [h for h in self.history if h["values"] != values]
        self.history = [entry] + self.history[:2]
        self.fill_history()

    def fill_history(self):
        self.history_box.clear()
        for h in self.history:
            o, f, ld, td = h["values"]
            mark = "  ✓" if h["values"] == self.saved_params else ""
            self.history_box.addItem(f"{h['time']} · {o:.2f}/{f:.2f}/{ld:.0f}/{td:.0f} · {h['notes']} нот{mark}")
            self.history_box.setItemData(self.history_box.count() - 1,
                                         f"onset {o:.2f}, frame {f:.2f}, гучність від {ld:.0f} дБ, "
                                         f"чистота тону від {td:.0f} дБ", Qt.ToolTipRole)
        self.history_box.setCurrentIndex(0)

    def save_analysis(self):
        if self.current is None:
            return
        from improv.pipeline import save
        folder, notes, result, save_args = self.current
        try:
            save(folder, notes, result, save_args)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.critical(self, "Збереження", f"Не вдалося зберегти аналіз:\n{e}")
            return
        self.unsaved = False
        self.saved_params = used_values(save_args)
        self.fill_history()
        self.update_buttons()
        self.statusBar().showMessage(f"Аналіз збережено: {folder}")

    def run_full_pass(self, wav, folder, source, extra=None):
        if not self.reanalysis:
            self.history = []
            self.history_box.clear()
        self.last_pass = (wav, folder, source, extra)
        self.busy = True
        self.update_buttons()
        self.report.setHtml("<p><b>Розпізнаю весь запис і аналізую…</b> Це може зайняти від кількох "
                            "секунд до хвилини.</p>")

        deferred = self.reanalysis

        def work():
            try:
                from improv.pipeline import analyse_file, save
                notes, result, timing, save_args = analyse_file(wav, source, extra)
                if not deferred:
                    save(folder, notes, result, save_args)
                self.bridge.finished.emit((notes, result, folder, timing, save_args, not deferred))
            except Exception as e:
                traceback.print_exc()
                self.bridge.finished.emit(e)

        threading.Thread(target=work, daemon=True).start()

    def on_finished(self, payload):
        self.busy = False
        if self.reanalysis_pending:
            self.reanalysis_pending = False
            self.reanalyse()
            return
        if isinstance(payload, Exception):
            self.reanalysis = False
            self.update_buttons()
            self.report.setHtml(f"<p style='color:red'>Помилка: {payload}</p>")
            return
        notes, result, folder, timing, save_args, saved = payload
        self.notes = notes
        self.current = (folder, notes, result, save_args)
        self.unsaved = not saved
        if saved:
            self.saved_params = used_values(save_args)
        self.remember(result, used_values(save_args))
        self.total_sec = timing.get("audio_sec") or result.get("duration_sec") or 0.0
        self.time_lbl.setText(f"{fmt_time(0)}/{fmt_time(self.total_sec)}")
        self.update_buttons()
        self.roll.set_notes(notes, final=True)
        self.roll.set_analysis(result)
        self.play_src = None
        self.notes_audio = None
        if self.reanalysis:
            self.show_position(self.cursor)
        else:
            self.cursor = 0.0
            self.scroll.horizontalScrollBar().setValue(0)
        self.reanalysis = False
        self.report.setHtml(self.report_html(result, folder, timing, save_args[2].get("noise_filter")))
        self.update_buttons()
        self.statusBar().showMessage("Пороги змінено, аналіз ще не збережено (кнопка «Зберегти аналіз»)"
                                     if self.unsaved else f"Збережено: {folder}")

    def report_html(self, r, folder, timing, nf=None):
        removed = ""
        if nf:
            merged = nf.get("merged_repeats", 0)
            joined = f"Повторних спрацювань тієї самої ноти злито: {merged}. " if merged else ""
            removed = (f"<p style='color:#888'>{joined}Фільтр шуму відкинув "
                       f"{nf['removed_quiet'] + nf['removed_no_tone']} з {nf['notes_found'] - merged} нот: "
                       f"тихіших за {nf['min_loudness_db']:.0f} дБ - "
                       f"{nf['removed_quiet']}, без чіткого тону - {nf['removed_no_tone']}.</p>")
        if not r.get("notes_count"):
            return "<p>Нот не знайдено. Перевірте мікрофон, рівень звуку і пороги фільтра шуму.</p>" + removed
        h = [f"<h3>Аналіз</h3><p>Нот: <b>{r['notes_count']}</b>, тривалість {r['duration_sec']} с, "
             f"діапазон {r['range'][0]} - {r['range'][1]}, у середньому {r['notes_per_sec']} нот/с.</p>", removed]
        k = r.get("key")
        if k:
            h.append(f"<p><b>Тональність:</b> {k['key']} (впевненість {k['confidence']}; "
                     f"інші варіанти: {', '.join(k['alternatives'])})</p>")
        h.append(f"<p><b>Темп:</b> {r['tempo_bpm'] or 'не визначено'}"
                 f"{' ударів/хв (оцінка)' if r['tempo_bpm'] else ''}</p>")
        if r["top_chords"]:
            items = ", ".join(f"{c['chord']} (×{c['times']}, {c['seconds']} с)" for c in r["top_chords"])
            h.append(f"<p><b>Найчастіші акорди:</b> {items}</p>")
        ph = r.get("phrases", [])
        if ph:
            h.append(f"<p><b>Фрази</b> (розділені паузами від 0.4 с): {len(ph)}; "
                     + ", ".join(f"{p['start']}-{p['end']} с" for p in ph[:12])
                     + (" …" if len(ph) > 12 else "") + "</p>")
        if r["repeated_fragments"]:
            h.append("<p><b>Повторювані фрагменти мелодії</b> (кольорові смуги під піано-ролом):</p><ul>")
            for i, f in enumerate(r["repeated_fragments"]):
                col = FRAG_COLORS[i % len(FRAG_COLORS)]
                times = ", ".join(f"{t} с" for t in f["start_times"])
                h.append(f"<li><span style='color:{col}'><b>{chr(65 + i)}</b></span>: "
                         f"{f['length_notes']} нот ({' '.join(f['first_notes'])}), "
                         f"звучить {f['count']}×: {times}</li>")
            h.append("</ul>")
        else:
            h.append("<p><b>Повторюваних фрагментів</b> не знайдено.</p>")
        h.append(f"<p style='color:#888'>Розпізнавання {timing['transcription_sec']} с, аналіз "
                 f"{timing['analysis_sec']} с для {timing['audio_sec']} с звуку.<br>"
                 f"Файли: {folder}</p>")
        return "".join(h)

    def play_audio(self):
        if self.wav_path and self.wav_path.exists():
            import librosa
            y, sr = librosa.load(str(self.wav_path), sr=None, mono=True)
            self.start_playback((y, sr))

    def play_notes(self):
        if not self.notes:
            return
        if self.notes_audio is None:
            self.statusBar().showMessage("Готую звук нот…")
            QApplication.processEvents()
            y, sr, source = playback.render_piano(self.notes)
            self.notes_audio = (y, sr)
            self.statusBar().showMessage("Звук нот: " + source)
        self.start_playback(self.notes_audio)

    def start_playback(self, src, start=None):
        self.play_src = src
        y, sr = src
        t = self.cursor if start is None else start
        if t >= len(y) / sr - 0.05:
            t = 0.0
        self.cursor = t
        playback.play(y, sr, t)
        self.playing = True
        self.play_timer.start()

    def stop_playback(self, reset=False):
        if self.playing:
            self.cursor = playback.player().position
        playback.stop()
        self.playing = False
        self.play_timer.stop()
        if reset:
            self.cursor = 0.0
            self.play_src = None
            self.roll.set_play_t(None)
            self.keys.set_active(())

    def play_tick(self):
        pl = playback.player()
        if not pl.active:
            self.playing = False
            self.play_timer.stop()
            self.cursor = 0.0
            self.show_position(None)
            return
        scrubbing = self.follow_mode() and time.monotonic() < self.manual_until
        self.show_position(self.cursor if scrubbing else pl.position)

    def follow_mode(self):
        return self.mode_box.currentIndex() == 0

    def show_position(self, t, scroll=True):
        self.roll.set_play_t(t)
        self.keys.set_active(self.roll.active_pitches(t) if t is not None else ())
        self.time_lbl.setText(f"{fmt_time(t or 0.0)}/{fmt_time(self.total_sec)}")
        if t is None:
            return
        if not scroll or time.monotonic() < self.manual_until:
            return
        bar = self.scroll.horizontalScrollBar()
        x = self.roll.x_of(t)
        if self.follow_mode():
            bar.setValue(max(0, x - FOLLOW_X))
        else:
            rel = x - bar.value()
            if rel < 0 or rel > self.scroll.viewport().width() - 40:
                bar.setValue(max(0, x - 40))

    def update_padding(self):
        if self.follow_mode():
            self.roll.set_padding(FOLLOW_X, max(0, self.scroll.viewport().width() - FOLLOW_X))
            self.roll.zoom_anchor = FOLLOW_X
        else:
            self.roll.set_padding(0, 0)
            self.roll.zoom_anchor = None

    def on_mode_changed(self, _):
        self.manual_until = 0.0
        self.update_padding()
        if self.roll.play_t is not None:
            self.show_position(self.roll.play_t)

    def on_panned(self):
        """Стрічку посунули колесом, мишею чи клавішами.

        У режимі «Ноти їдуть до риски» риска нерухома, тож рух стрічки = перемотка: під рискою
        опиняється інша секунда. В іншому режимі просто на кілька секунд вимикається автопрокрутка.
        """
        follow = self.follow_mode()
        self.manual_until = time.monotonic() + (0.4 if follow else 3.0)
        if not follow or not self.roll.final:
            return
        self.cursor = self.roll.t_of(self.scroll.horizontalScrollBar().value() + FOLLOW_X)
        self.show_position(self.cursor, scroll=False)
        if self.playing:
            self.seek_timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.update_padding()

    def on_seek(self, t):
        self.manual_until = 0.0
        self.cursor = t
        if self.playing and self.play_src is not None:
            self.start_playback(self.play_src, t)
        else:
            self.show_position(t)

    def open_folder(self):
        target = self.folder or storage.SESSIONS_DIR
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def update_buttons(self):
        rec = self.recorder.running
        self.rec_btn.setEnabled(not self.busy)
        self.open_btn.setEnabled(not rec and not self.busy)
        self.device_box.setEnabled(not rec)
        self.thresholds.setEnabled(not rec)
        self.history_box.setEnabled(not rec and len(self.history) > 1)
        self.save_btn.setEnabled(not rec and not self.busy and self.unsaved)
        has = self.wav_path is not None and not rec and not self.busy
        self.play_audio_btn.setEnabled(has)
        self.play_notes_btn.setEnabled(has and bool(self.notes))

    def closeEvent(self, e):
        QSettings("ImprovCapture", "ImprovCapture").setValue("side_split", self.main_split.saveState())
        if self.recorder.running:
            self.recorder.stop()
        self.stop_playback()
        e.accept()


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
