"""The popover: the Freefall panel, opened from the tray icon.

- Ask field: type a request, or hold the Talk button (the talk shortcut,
  Ctrl+Space, does the same from any app).
- Mode switch: Dry-run | Drive | Guide (Drive needs its opt-in in Settings).
- The running task: steps with statuses, replies, and one big Stop.
- Footer: what goes where ("Screen -> https://your-endpoint") while running.

It only draws; the controller (tray.FreefallApp) wires the signals to the
session, recorder, overlay and config.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPushButton, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)


class ModeBar(QWidget):
    mode_changed = Signal(str)

    MODES = (("Dry-run", "dry-run"), ("Drive", "drive"), ("Guide", "guide"))

    def __init__(self) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._buttons = {}
        for label, mode in self.MODES:
            btn = QToolButton()
            btn.setText(label)
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda _c, m=mode: self.mode_changed.emit(m))
            lay.addWidget(btn)
            self._buttons[mode] = btn
        self.set_mode("dry-run")

    def set_mode(self, mode: str) -> None:
        for m, btn in self._buttons.items():
            btn.setChecked(m == mode)

    def set_drive_allowed(self, allowed: bool) -> None:
        self._buttons["drive"].setEnabled(bool(allowed))
        if not allowed and self._buttons["drive"].isChecked():
            self.set_mode("dry-run")


class Popover(QWidget):
    ask_submitted = Signal(str)
    stop_clicked = Signal()
    talk_pressed = Signal()
    talk_released = Signal()
    mode_changed = Signal(str)
    settings_requested = Signal()
    onboarding_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setFixedWidth(400)
        self.setMinimumHeight(330)
        self.setObjectName("popover")
        self.setStyleSheet("""
            QWidget#popover { background: #0f172a; border: 1px solid #334155;
                              border-radius: 10px; }
            QLabel { color: #e2e8f0; font-size: 12px; }
            QLabel#title { color: #fff; font-size: 15px; font-weight: 700; }
            QLabel#provider { color: #94a3b8; font-size: 11px; }
            QLabel#status { color: #94a3b8; font-size: 11px; }
            QLabel#reply { color: #e0f2fe; font-size: 12px;
                           background: #1e293b; border-radius: 8px;
                           padding: 6px; }
            QLineEdit { background: #1e293b; color: #e2e8f0; border: 1px solid #334155;
                         border-radius: 8px; padding: 8px; font-size: 13px; }
            QLineEdit:focus { border-color: #0ea5e9; }
            QPushButton { background: #0ea5e9; color: white; border-radius: 8px;
                          padding: 8px 14px; font-size: 13px; font-weight: 600; }
            QPushButton:hover { background: #38bdf8; }
            QPushButton#talk { background: #1e293b; border: 1px solid #0ea5e9; }
            QPushButton#talk:checked { background: #0ea5e9; }
            QPushButton#stop { background: #b91c1c; padding: 10px; }
            QPushButton#stop:hover { background: #dc2626; }
            QToolButton { background: #1e293b; color: #cbd5e1; border-radius: 6px;
                           padding: 5px 10px; font-size: 12px; }
            QToolButton:checked { background: #0ea5e9; color: white; }
            QToolButton:disabled { color: #64748b; }
            QListWidget { background: #111a2e; color: #cbd5e1;
                           border: 1px solid #1e293b; border-radius: 8px;
                           font-size: 11px; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Freefall")
        title.setObjectName("title")
        self.provider_label = QLabel("Demo (offline)")
        self.provider_label.setObjectName("provider")
        self.provider_label.setWordWrap(True)
        gear = QToolButton()
        gear.setText("Settings")
        gear.clicked.connect(self.settings_requested.emit)
        header.addWidget(title)
        header.addWidget(self.provider_label, 1)
        header.addWidget(gear)
        root.addLayout(header)

        self.mode_bar = ModeBar()
        self.mode_bar.mode_changed.connect(self.mode_changed.emit)
        root.addWidget(self.mode_bar)

        ask = QHBoxLayout()
        self.ask_field = QLineEdit()
        self.ask_field.setPlaceholderText("Ask Freefall to do something...")
        self.ask_field.returnPressed.connect(self._send)
        self.ask_field.setMinimumWidth(200)
        ask.addWidget(self.ask_field, 1)
        self.talk_button = QPushButton("Talk")
        self.talk_button.setObjectName("talk")
        self.talk_button.setCheckable(True)
        self.talk_button.setToolTip("Hold to talk (or hold Ctrl+Space anywhere)")
        ask.addWidget(self.talk_button)
        self.ask_button = QPushButton("Ask")
        self.ask_button.clicked.connect(self._send)
        ask.addWidget(self.ask_button)
        root.addLayout(ask)

        self.steps = QListWidget()
        self.steps.setMinimumHeight(120)
        self.steps.setWordWrap(True)
        root.addWidget(self.steps, 1)

        self.reply_label = QLabel("")
        self.reply_label.setObjectName("reply")
        self.reply_label.setWordWrap(True)
        self.reply_label.setTextFormat(Qt.PlainText)
        root.addWidget(self.reply_label)

        self.stop_button = QPushButton("Stop   (Esc Esc)")
        self.stop_button.setObjectName("stop")
        self.stop_button.clicked.connect(self.stop_clicked.emit)
        root.addWidget(self.stop_button)

        self.status_label = QLabel("Idle")
        self.status_label.setObjectName("status")
        root.addWidget(self.status_label)

        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.MinimumExpanding)

    # ---- controller calls ----------------------------------------------------
    def _send(self) -> None:
        text = self.ask_field.text().strip()
        if text:
            self.ask_submitted.emit(text)
            self.ask_field.clear()

    def send_text(self, text: str) -> None:
        """Voice results land here: ask them like typed text."""
        if text and text.strip():
            self.ask_submitted.emit(text.strip())

    def set_provider_label(self, text: str) -> None:
        self.provider_label.setText(text)

    def set_mode(self, mode: str) -> None:
        self.mode_bar.set_mode(mode)

    def set_drive_allowed(self, allowed: bool) -> None:
        self.mode_bar.set_drive_allowed(allowed)

    def set_talking(self, on: bool) -> None:
        self.talk_button.setChecked(on)
        if on:
            self.set_status("listening", "listening...")

    def set_status(self, state: str, note: str = "") -> None:
        labels = {
            "idle": "Idle",
            "listening": "Listening",
            "thinking": "Thinking",
            "working": "Working",
            "paused": "Paused",
            "done": "Done",
            "error": "Error",
        }
        text = labels.get(state, state)
        if note:
            text = f"{text} - {note}"
        self.status_label.setText(text)

    def add_step(self, cmd, status: str, note: str = "") -> None:
        raw = getattr(cmd, "raw", "") or (cmd if isinstance(cmd, str) else "?")
        icons = {"running": "...", "ran": "[ok]", "dry-run": "[dry]",
                 "refused": "[no]", "skipped": "[skip]", "invalid": "[bad]",
                 "reply": "[say]", "confirmed": "[?]", "running ": "..."}
        icon = icons.get(status, f"[{status}]")
        text = f"{icon} {raw}"
        if note:
            text = f"{text}\n     {note}"
        self.steps.addItem(text)
        self.steps.scrollToBottom()

    def set_reply(self, text: str) -> None:
        self.reply_label.setText(text)

    def clear_task(self) -> None:
        self.steps.clear()
        self.reply_label.setText("")

    def set_running(self, running: bool) -> None:
        self.stop_button.setEnabled(True)

    def focus_ask(self) -> None:
        self.ask_field.setFocus()


class ConfirmDialog(QDialog):
    """The confirmation pill: risky action, countdown, Cancel / Now."""

    def __init__(self, parent, detail: str, seconds: int = 30) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWindowTitle("Freefall asks")
        self._seconds = seconds
        self._result = None
        lay = QVBoxLayout(self)
        head = QLabel("Freefall wants to do something you cannot undo:")
        head.setWordWrap(True)
        lay.addWidget(head)
        body = QLabel(detail)
        body.setStyleSheet("font-weight: 600;")
        body.setWordWrap(True)
        lay.addWidget(body)
        self.countdown = QLabel(f"Runs in {seconds} seconds")
        lay.addWidget(self.countdown)
        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self._cancel)
        now = QPushButton("Do it now")
        now.setDefault(True)
        now.clicked.connect(self._now)
        buttons.addWidget(cancel)
        buttons.addWidget(now)
        lay.addLayout(buttons)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

    def _tick(self) -> None:
        self._seconds -= 1
        if self._seconds <= 0:
            self._cancel()
        else:
            self.countdown.setText(f"Runs in {self._seconds} seconds")

    def _cancel(self) -> None:
        self._result = False
        self.reject()

    def _now(self) -> None:
        self._result = True
        self.accept()

    def result_value(self) -> bool:
        return bool(self._result)

    def show_near_cursor(self) -> None:
        """Place the pill where the user is looking (at the pointer)."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        pos = QGuiApplication.cursor  # not available; use screen centre fallback
        x = avail.center().x() - self.width() // 2
        y = avail.top() + 80
        try:
            from PySide6.QtGui import QCursor
            cur = QCursor.pos()
            x = max(avail.left(), min(avail.right() - self.width(),
                                      cur.x() - self.width() // 2))
            y = max(avail.top(), min(avail.bottom() - self.height(),
                                     cur.y() + 18))
        except Exception:
            pass
        self.move(int(x), int(y))
