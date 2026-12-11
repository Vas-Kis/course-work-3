"""Віджет піано-ролу: по горизонталі час, по вертикалі клавіші фортепіано (A0..C8)."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

LOW, HIGH = 21, 108          # A0 .. C8
KEY_H = 5                    # висота одного рядка (пікселів)
TOP = 22                     # смуга зверху для назв акордів
BOTTOM = 34                  # смуга знизу: шкала часу + повтори
BLACK = {1, 3, 6, 8, 10}
FRAG_COLORS = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4"]
ACTIVE = "#ffb000"
PLAYHEAD = "#2ca02c"
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def y_of(pitch: int) -> int:
    return TOP + (HIGH - pitch) * KEY_H


class Keyboard(QWidget):
    """Нерухома вертикальна клавіатура зліва; клавіші, що зараз звучать, підсвічуються."""

    def __init__(self):
        super().__init__()
        self.active = set()
        self.setFixedWidth(56)
        self.setFixedHeight(TOP + (HIGH - LOW + 1) * KEY_H + BOTTOM)

    def set_active(self, pitches):
        pitches = set(pitches)
        if pitches != self.active:
            self.active = pitches
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        w = self.width()
        p.fillRect(0, TOP, w, (HIGH - LOW + 1) * KEY_H, QColor("#fafafa"))
        p.setFont(QFont("Sans", 7))
        for m in range(LOW, HIGH + 1):
            y = y_of(m)
            black = m % 12 in BLACK
            if m in self.active:
                p.fillRect(0, y, w if not black else int(w * 0.6), KEY_H, QColor(ACTIVE))
            elif black:
                p.fillRect(0, y, int(w * 0.6), KEY_H, QColor("#333"))
            if m % 12 in (0, 5):
                p.setPen(QColor("#bbb"))
                p.drawLine(0, y + KEY_H, w, y + KEY_H)
            if m % 12 == 0:
                p.setPen(QColor("#000"))
                p.drawText(QRectF(w - 22, y - 4, 20, 12), Qt.AlignRight | Qt.AlignVCenter, f"C{m // 12 - 1}")
        p.setPen(QColor("#888"))
        p.drawLine(w - 1, TOP, w - 1, y_of(LOW) + KEY_H)
        p.end()


class PianoRoll(QWidget):
    seek = Signal(float)

    def __init__(self):
        super().__init__()
        self.px_per_sec = 80
        self.notes = []          # список Note
        self.final = False       # False - чернеткові (наживо), True - після повного проходу
        self.now = 0.0           # поточний час запису (червона лінія)
        self.chords = []         # [{"start","end","chord"}]
        self.fragments = []      # результат analysis.repeated_fragments
        self.play_t = None       # позиція відтворення (зелена лінія), None - не показувати
        self.extra_px = 0        # запас праворуч, щоб у режимі «ноти їдуть до риски» дійти до кінця
        self.setFixedHeight(TOP + (HIGH - LOW + 1) * KEY_H + BOTTOM)
        self._resize()

    def clear(self):
        self.notes, self.chords, self.fragments, self.now, self.final = [], [], [], 0.0, False
        self.play_t = None
        self._resize()
        self.update()

    def duration(self):
        end = max([n.end for n in self.notes], default=0.0)
        return max(end, self.now, 10.0)

    def _resize(self):
        self.setFixedWidth(int((self.duration() + 2) * self.px_per_sec) + self.extra_px)

    def set_extra_px(self, px):
        if px != self.extra_px:
            self.extra_px = px
            self._resize()

    def set_play_t(self, t):
        self.play_t = t
        self.update()

    def active_pitches(self, t):
        return {n.pitch for n in self.notes if n.start <= t < n.end}

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.final:
            self.seek.emit(max(0.0, ev.position().x() / self.px_per_sec))

    def set_notes(self, notes, final=False):
        self.notes, self.final = list(notes), final
        self._resize()
        self.update()

    def add_notes(self, notes):
        self.notes.extend(notes)
        self._resize()
        self.update()

    def set_now(self, t):
        self.now = t
        self._resize()
        self.update()

    def set_analysis(self, result):
        self.chords = result.get("chord_sequence", [])
        self.fragments = result.get("repeated_fragments", [])
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        r = ev.rect()
        pps = self.px_per_sec
        # фон: рядки білих і чорних клавіш
        for m in range(LOW, HIGH + 1):
            p.fillRect(r.left(), y_of(m), r.width(), KEY_H,
                       QColor("#e4e4e4") if m % 12 in BLACK else QColor("#f7f7f7"))
            if m % 12 == 0:
                p.setPen(QColor("#c8c8c8"))
                p.drawLine(r.left(), y_of(m) + KEY_H, r.right(), y_of(m) + KEY_H)
        # сітка секунд і шкала часу
        bottom = y_of(LOW) + KEY_H
        p.setFont(QFont("Sans", 7))
        first, last = int(r.left() / pps), int(r.right() / pps) + 1
        for s in range(first, last + 1):
            x = s * pps
            p.setPen(QColor("#d0d0d0") if s % 5 else QColor("#a0a0a0"))
            p.drawLine(x, TOP, x, bottom)
            if s % 5 == 0:
                p.setPen(QColor("#000"))
                p.drawText(x + 2, bottom + 11, f"{s // 60}:{s % 60:02d}")
        # ноти
        for n in self.notes:
            x1, x2 = n.start * pps, n.end * pps
            if x2 < r.left() or x1 > r.right():
                continue
            sounding = self.play_t is not None and n.start <= self.play_t < n.end
            base = QColor(ACTIVE) if sounding else QColor("#1f77b4") if self.final else QColor("#ff8c00")
            base.setAlphaF(1.0 if sounding else 0.35 + 0.65 * n.velocity / 127)
            p.fillRect(QRectF(x1, y_of(n.pitch), max(2.0, x2 - x1), KEY_H - 1), base)
        # назви акордів зверху
        p.setFont(QFont("Sans", 8))
        p.setPen(QColor("#222"))
        fm = p.fontMetrics()
        last_end = -100
        for c in self.chords:
            x = c["start"] * pps
            if x > last_end + 6:  # щоб написи не налазили один на один
                p.drawText(int(x) + 2, 15, c["chord"])
                last_end = x + fm.horizontalAdvance(c["chord"])
        # повторювані фрагменти: кольорові смуги внизу
        for i, f in enumerate(self.fragments):
            col = QColor(FRAG_COLORS[i % len(FRAG_COLORS)])
            letter = chr(ord("A") + i)
            for a, b in zip(f["start_times"], f["end_times"]):
                p.fillRect(QRectF(a * pps, bottom + 15 + (i % 3) * 6, (b - a) * pps, 5), col)
                p.setPen(col)
                p.drawText(int(a * pps) - 9, bottom + 21 + (i % 3) * 6, letter)
        # червона лінія «зараз»
        if not self.final and self.now > 0:
            p.setPen(QPen(QColor("#d62728"), 2))
            p.drawLine(int(self.now * pps), TOP, int(self.now * pps), bottom)
        if self.play_t is not None:
            p.setPen(QPen(QColor(PLAYHEAD), 2))
            p.drawLine(int(self.play_t * pps), TOP, int(self.play_t * pps), bottom)
        p.end()
