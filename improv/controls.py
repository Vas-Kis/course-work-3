"""Панель порогів розпізнавання: два повзунки з полями для точного числа."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget

LIMITS = (0.10, 0.90)


class ThresholdRow(QWidget):
    changed = Signal(float)

    def __init__(self, title: str, hint: str, value: float, tooltip: str):
        super().__init__()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(LIMITS[0] * 100), int(LIMITS[1] * 100))
        self.slider.setValue(round(value * 100))
        self.spin = QDoubleSpinBox()
        self.spin.setRange(*LIMITS)
        self.spin.setSingleStep(0.01)
        self.spin.setDecimals(2)
        self.spin.setValue(value)
        self.spin.setFixedWidth(62)
        self.slider.valueChanged.connect(lambda v: self._sync(v / 100))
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
        v = round(float(v), 2)
        for w, val in ((self.slider, round(v * 100)), (self.spin, v)):
            if (w.value() if w is self.slider else round(w.value(), 2)) != val:
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)
        self.changed.emit(v)

    def value(self) -> float:
        return round(self.spin.value(), 2)


class ThresholdPanel(QWidget):
    """Поріг onset - наскільки впевнено мережа має «почути» удар, щоб почалася нота;
    поріг frame - до якого рівня нота вважається такою, що ще звучить."""

    changed = Signal()

    def __init__(self, onset: float, frame: float):
        super().__init__()
        self.onset = ThresholdRow("Поріг початку ноти (onset)", "нижче - більше нот", onset,
                                  "Нижче - ловить тихі ноти, але й більше зайвих.\n"
                                  "Вище - менше зайвих, але деякі тихі ноти пропускає.\n"
                                  "Стандарт Basic Pitch 0.50, за замовчуванням тут 0.60.")
        self.frame = ThresholdRow("Поріг звучання (frame)", "нижче - довші ноти", frame,
                                  "Нижче - ноти тягнуться довше (з педаллю чи відлунням).\n"
                                  "Вище - ноти коротші й чіткіше розділені.\n"
                                  "Стандарт Basic Pitch 0.30, за замовчуванням тут 0.40.")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.onset)
        lay.addWidget(self.frame)
        self.onset.changed.connect(lambda _: self.changed.emit())
        self.frame.changed.connect(lambda _: self.changed.emit())

    def set_values(self, onset: float, frame: float):
        """Ставить пороги без сигналу changed (перерахунок запускає той, хто викликав)."""
        for row, v in ((self.onset, onset), (self.frame, frame)):
            for w, val in ((row.slider, round(v * 100)), (row.spin, v)):
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)

    def values(self) -> tuple[float, float]:
        return self.onset.value(), self.frame.value()
