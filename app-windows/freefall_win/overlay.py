"""The on-screen companion: a translucent, click-through, always-on-top
widget that shows where the agent is about to act and what it is doing.

States, like the macOS companion: Idle (hidden), Listening (pulsing rings
while you hold the talk shortcut), Thinking (shimmer), Working (dot at
the target), Paused (amber), Done (lands and fades), Error (red, one
shake, plain message).

Positions arrive in PHYSICAL screen pixels (what the camera and the
executor speak); Qt wants logical coordinates, so the overlay converts
through the primary screen's device pixel ratio.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QPainter, QPen, QTextDocument)
from PySide6.QtWidgets import QWidget

STATE_COLORS = {
    "idle": QColor("#94a3b8"),
    "listening": QColor("#3b82f6"),
    "thinking": QColor("#a78bfa"),
    "working": QColor("#0ea5e9"),
    "paused": QColor("#f59e0b"),
    "error": QColor("#ef4444"),
    "done": QColor("#22c55e"),
}

DOT_RADIUS = 9
WIDGET_W, WIDGET_H = 360, 200  # room for label and bubble around the dot


class CompanionOverlay(QWidget):
    """Dot + rings + label + reply bubble, on top of everything."""

    hidden = Signal()

    def __init__(self) -> None:
        super().__init__(None,
                         Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.Tool | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.resize(WIDGET_W, WIDGET_H)
        self._state = "idle"
        self._note = ""
        self._phase = 0.0
        self._label = ""
        self._reply = ""
        self._reply_until = 0
        self._shake = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.hide()

    # ---- public API (called from the UI thread) ----------------------------
    def set_state(self, state: str, note: str = "") -> None:
        self._state = state if state in STATE_COLORS else "working"
        self._note = note
        if state == "idle":
            self.hide()
            return
        if state == "error":
            self._shake = 10
        if state == "done":
            QTimer.singleShot(1600, self._maybe_hide)
        if not self.isVisible():
            self.show()
        self._start_timer()
        self.update()

    def show_at(self, x: int, y: int, label: str = "") -> None:
        """Physical screen pixels -> place the dot there and show.

        The widget moves so its CENTER lands on the target point; the dot
        is painted at the center. Any label/bubble is laid out relative
        to the center.
        """
        lx, ly = self._to_logical(int(x), int(y))
        self.move(int(lx) - WIDGET_W // 2, int(ly) - WIDGET_H // 2)
        if label:
            self._label = str(label)[:120]
        if not self.isVisible():
            self.show()
        if self._state == "idle":
            self._state = "working"
            self._start_timer()
        self.update()

    def show_reply(self, text: str) -> None:
        import time
        self._reply = str(text)[:240]
        self._reply_until = time.time() + 5.0
        if not self.isVisible():
            self.show()
        self._start_timer()
        self.update()

    # ---- internals -----------------------------------------------------------
    def _to_logical(self, x: int, y: int) -> tuple:
        from PySide6.QtWidgets import QApplication
        ratio = 1.0
        try:
            screen = QApplication.primaryScreen()
            if screen:
                ratio = screen.devicePixelRatio() or 1.0
        except Exception:
            pass
        # Keep the dot inside the widget box; clamp label positions later.
        return x / ratio, y / ratio

    def _maybe_hide(self) -> None:
        if self._state == "done":
            self.hide()
            self._state = "idle"
            self._label = ""
            self._timer.stop()

    def _start_timer(self) -> None:
        if not self._timer.isActive():
            self._timer.start(90)

    def _tick(self) -> None:
        import time
        self._phase += 0.16
        if self._shake:
            self._shake = max(0, self._shake - 1)
        if self._reply and time.time() > self._reply_until:
            self._reply = ""
        if self._state == "done":
            pass  # hidden by singleShot
        self.update()
        if (self._state in ("idle",) and not self._reply):
            self._timer.stop()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        shake_dx = (self._shake % 2) * (3 if self._shake else 0)
        center = QPointF(WIDGET_W / 2 + shake_dx, WIDGET_H / 2)
        color = STATE_COLORS.get(self._state, STATE_COLORS["working"])

        # Listening: pulsing rings.
        if self._state == "listening":
            for i in range(3):
                r = DOT_RADIUS + 6 + ((self._phase + i * 0.33) % 1.0) * 26
                pen = QPen(color)
                pen.setWidthF(2.2 * (1 - ((self._phase + i * 0.33) % 1.0)))
                painter.setPen(pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(center, r, r)

        # Thinking: shimmer arc.
        if self._state == "thinking":
            pen = QPen(color)
            pen.setWidthF(3.0)
            painter.setPen(pen)
            span = int(120 * 16)
            start = int((self._phase * 220) % 360) * 16
            rect = QRectF(center.x() - 16, center.y() - 16, 32, 32)
            painter.drawArc(rect, start, span)
            painter.drawArc(rect, (start + 180 * 16) % 5760, span)

        # The dot.
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(center, DOT_RADIUS, DOT_RADIUS)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(center, DOT_RADIUS // 3, DOT_RADIUS // 3)

        # Label under the dot.
        if self._label:
            self._pill(painter, center, self._label, below=True)
        if self._note and self._state in ("paused", "error"):
            self._pill(painter, center, self._note[:80], below=True)

        # Reply bubble above the dot.
        if self._reply:
            self._bubble(painter, center, self._reply)
        painter.end()

    def _pill(self, painter, center, text, below: bool) -> None:
        doc = QTextDocument()
        doc.setDefaultFont(QFont(self.font()))
        doc.setPlainText(text)
        w, h = doc.idealWidth() + 16, doc.size().height() + 8
        x = center.x() - w / 2
        y = center.y() + DOT_RADIUS + 8 if below else center.y() - DOT_RADIUS - 8 - h
        rect = QRectF(x, y, w, h)
        painter.setBrush(QColor(15, 23, 42, 235))
        painter.setPen(QPen(QColor("#e2e8f0"), 1))
        painter.drawRoundedRect(rect, 8, 8)
        painter.setPen(QColor("#e2e8f0"))
        painter.drawText(rect.adjusted(8, 4, -8, -4),
                         Qt.AlignLeft | Qt.AlignVCenter, text)

    def _bubble(self, painter, center, text) -> None:
        doc = QTextDocument()
        doc.setDefaultFont(QFont(self.font()))
        doc.setPlainText(text)
        w = doc.idealWidth() + 18
        h = doc.size().height() + 12
        rect = QRectF(center.x() - w / 2, center.y() - DOT_RADIUS - h - 14, w, h)
        rect.translate(0, -8)
        painter.setBrush(QColor(15, 23, 42, 235))
        painter.setPen(QPen(QColor("#7dd3fc"), 1))
        painter.drawRoundedRect(rect, 10, 10)
        painter.setPen(QColor("#e0f2fe"))
        painter.drawText(rect.adjusted(9, 6, -9, -6),
                         Qt.AlignLeft | Qt.AlignVCenter, text)
