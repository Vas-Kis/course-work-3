"""Панель порогів розпізнавання: повзунки з полями для точного числа."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget


class ThresholdRow(QWidget):
    changed = Signal(float)

    def __init__(self, title: str, hint: str, value: float, tooltip: str,
                 lo: float = 0.10, hi: float = 0.90, step: float = 0.01, decimals: int = 2, suffix: str = ""):
        super().__init__()
        self.scale = round(1 / step)
        self.decimals = decimals
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(round(lo * self.scale), round(hi * self.scale))
        self.slider.setValue(round(value * self.scale))
        self.spin = QDoubleSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(decimals)
        self.spin.setSuffix(suffix)
        self.spin.setValue(value)
        self.spin.setFixedWidth(max(80, self.spin.sizeHint().width()))
        self.slider.valueChanged.connect(lambda v: self._sync(v / self.scale))
        self.spin.valueChanged.connect(self._sync)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(QLabel(title))
        row = QHBoxLayout()
        row.addWidget(self.slider, 1)
        row.addWidget(self.spin)
        lay.addLayout(row)
        note = QLabel(hint)
        note.setStyleSheet("color:#888; font-size:8pt")
        lay.addWidget(note)
        self.setToolTip(tooltip)

    def _sync(self, v):
        v = round(float(v), self.decimals)
        self.set_value(v)
        self.changed.emit(v)

    def set_value(self, v):
        for w, val in ((self.slider, round(v * self.scale)), (self.spin, v)):
            w.blockSignals(True)
            w.setValue(val)
            w.blockSignals(False)

    def value(self) -> float:
        return round(self.spin.value(), self.decimals)


class ThresholdPanel(QWidget):
    """Пороги Basic Pitch (onset, frame) і фільтр шуму (гучність, чистота тону)."""

    changed = Signal()

    def __init__(self, onset: float, frame: float, loudness_db: float, tone_db: float):
        super().__init__()
        self.onset = ThresholdRow("Поріг початку ноти (onset)", "нижче - більше нот", onset,
                                  "Нижче - ловить тихі ноти, але й більше зайвих.\n"
                                  "Вище - менше зайвих, але деякі тихі ноти пропускає.\n"
                                  "Стандарт Basic Pitch 0.50, за замовчуванням тут 0.60.")
        self.frame = ThresholdRow("Поріг звучання (frame)", "нижче - довші ноти", frame,
                                  "Нижче - ноти тягнуться довше (з педаллю чи відлунням).\n"
                                  "Вище - ноти коротші й чіткіше розділені.\n"
                                  "Стандарт Basic Pitch 0.30, за замовчуванням тут 0.40.")
        self.loudness = ThresholdRow("Мінімальна гучність", "вище - менше тихих фонових звуків", loudness_db,
                                     "Ноти, тихіші за цей рівень на своєму початку, відкидаються.\n"
                                     "0 дБ - найгучніші місця запису, -20 дБ - у 10 разів тихіше.\n"
                                     "-60 дБ - фільтр фактично вимкнено.",
                                     lo=-60, hi=0, step=1, decimals=0, suffix=" дБ")
        self.tone = ThresholdRow("Чистота тону (фільтр стуку клавіш)", "вище - суворіше до шумів", tone_db,
                                 "Нота лишається, якщо на її висоті (або 2-й чи 3-й гармоніці)\n"
                                 "спектр виступає над сусідніми частотами хоча б на стільки дБ.\n"
                                 "Стук клавіш - шум без такого піка. 0 дБ - фільтр вимкнено.",
                                 lo=0, hi=20, step=1, decimals=0, suffix=" дБ")
        self.rows = (self.onset, self.frame, self.loudness, self.tone)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        for r in self.rows:
            lay.addWidget(r)
            r.changed.connect(lambda _: self.changed.emit())

    def set_values(self, *values):
        """Ставить значення без сигналу changed (перерахунок запускає той, хто викликав)."""
        for row, v in zip(self.rows, values):
            row.set_value(v)

    def values(self) -> tuple:
        return tuple(r.value() for r in self.rows)
