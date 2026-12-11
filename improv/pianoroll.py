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
MIN_PPS, MAX_PPS = 10, 800   # межі масштабу, пікселів на секунду
ZOOM_STEP = 1.15             # у скільки разів змінюється масштаб за один крок колеса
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
    panned = Signal()

    def __init__(self):
        super().__init__()
        self.px_per_sec = 80
        self.notes = []          # список Note
        self.final = False       # False - чернеткові (наживо), True - після повного проходу
        self.now = 0.0           # поточний час запису (червона лінія)
        self.chords = []         # [{"start","end","chord"}]
        self.fragments = []      # результат analysis.repeated_fragments
        self.play_t = None       # позиція відтворення (зелена лінія), None - не показувати
        self.pad_left = 0        # відступ зліва і запас праворуч: у режимі «ноти їдуть до риски»
        self.pad_right = 0       # нуль секунд стоїть під рискою, а кінець запису може до неї доїхати
        self.area = None
        self.zoom_anchor = None  # якщо задано, масштаб тримає на місці цю точку, а не точку під курсором
        self._press = None
        self._dragging = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.OpenHandCursor)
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
        self.setFixedWidth(int((self.duration() + 2) * self.px_per_sec) + self.pad_left + self.pad_right)

    def set_padding(self, left, right):
        if (left, right) != (self.pad_left, self.pad_right):
            self.pad_left, self.pad_right = left, right
            self._resize()
            self.update()

    def x_of(self, t):
        return int(t * self.px_per_sec) + self.pad_left

    def t_of(self, x):
        return max(0.0, (x - self.pad_left) / self.px_per_sec)

    def attach(self, area):
        """Прив'язка до QScrollArea, щоб стрічку можна було рухати й масштабувати прямо на ній."""
        self.area = area

    def _bar(self):
        return self.area.horizontalScrollBar()

    def _set_scroll(self, value):
        bar = self._bar()
        bar.setRange(0, max(0, self.width() - self.area.viewport().width()))
        bar.setValue(int(value))
        self.panned.emit()

    def scroll_by(self, dx):
        self._set_scroll(self._bar().value() + dx)

    def zoom(self, factor, anchor=None):
        """Масштаб по часу; точка під anchor (пікселі від лівого краю видимої частини) лишається на місці."""
        if self.area is None:
            return
        vw = self.area.viewport().width()
        if self.zoom_anchor is not None:
            anchor = self.zoom_anchor
        elif anchor is None:
            anchor = vw / 2
        t = self.t_of(self._bar().value() + anchor)
        new = min(MAX_PPS, max(MIN_PPS, self.px_per_sec * factor))
        if new == self.px_per_sec:
            return
        self.px_per_sec = new
        self._resize()
        self.update()
        bar = self._bar()
        bar.setRange(0, max(0, self.width() - vw))
        bar.setValue(int(self.x_of(t) - anchor))

    def wheelEvent(self, ev):
        if self.area is None:
            return super().wheelEvent(ev)
        d = ev.angleDelta()
        if ev.modifiers() & Qt.ControlModifier:
            if d.y():
                self.zoom(ZOOM_STEP ** (d.y() / 120), ev.position().x() - self._bar().value())
        else:
            delta = d.x() or d.y()
            self.scroll_by(-delta / 120 * self.area.viewport().width() * 0.1)
        ev.accept()

    def keyPressEvent(self, ev):
        if self.area is None:
            return super().keyPressEvent(ev)
        vw = self.area.viewport().width()
        key, ctrl = ev.key(), bool(ev.modifiers() & Qt.ControlModifier)
        if ctrl and key in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(1.25)
        elif ctrl and key == Qt.Key_Minus:
            self.zoom(0.8)
        elif ctrl and key == Qt.Key_0:
            self.zoom(80 / self.px_per_sec)
        elif key == Qt.Key_Left:
            self.scroll_by(-vw * 0.1)
        elif key == Qt.Key_Right:
            self.scroll_by(vw * 0.1)
        elif key == Qt.Key_PageUp:
            self.scroll_by(-vw * 0.9)
        elif key == Qt.Key_PageDown:
            self.scroll_by(vw * 0.9)
        elif key == Qt.Key_Home:
            self._set_scroll(0)
        elif key == Qt.Key_End:
            self._set_scroll(self.width())
        else:
            return super().keyPressEvent(ev)
        ev.accept()

    def set_play_t(self, t):
        self.play_t = t
        self.update()

    def active_pitches(self, t):
        return {n.pitch for n in self.notes if n.start <= t < n.end}

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.area is not None:
            self._press = (ev.globalPosition().x(), self._bar().value())
            self._dragging = False
        self.setFocus()

    def mouseMoveEvent(self, ev):
        if self._press is None or not ev.buttons() & Qt.LeftButton:
            return
        dx = ev.globalPosition().x() - self._press[0]
        if not self._dragging and abs(dx) > 4:
            self._dragging = True
            self.setCursor(Qt.ClosedHandCursor)
        if self._dragging:
            self._set_scroll(self._press[1] - dx)

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        if not self._dragging and self.final:
            self.seek.emit(self.t_of(ev.position().x()))
        self._press, self._dragging = None, False
        self.setCursor(Qt.OpenHandCursor)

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
        p.translate(self.pad_left, 0)
        r = ev.rect().translated(-self.pad_left, 0)
        pps = self.px_per_sec
        p.fillRect(r.left(), r.top(), r.width(), r.height(), QColor("#fbfbfb"))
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
        first, last = max(0, int(r.left() / pps)), int(r.right() / pps) + 1
        for s in range(first, last + 1):
            x = int(s * pps)
            if s % 5 and pps < 20:
                continue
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
