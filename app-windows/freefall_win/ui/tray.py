"""The tray application: wiring, the worker thread, the tray icon.

The controller owns the settings, camera, input backend, recorder, hotkey
manager, overlay and popover. Sessions and speech-to-text run on one
worker thread; every UI update hops back to the Qt thread through
signals, and confirmations hop forward through a signal plus an event.

The tray menu: Show the popover, Settings, Run onboarding again, Quit.
Left-clicking the icon toggles the popover.
"""

from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QMenu, QSystemTrayIcon)

from .. import APP_NAME, __version__
from .. import safety
from ..config import Provider, Settings, load_settings, save_settings
from ..hotkeys import parse_hotkey
from ..overlay import CompanionOverlay
from ..session import TaskSession
from ..stt import transcribe
from ..providers import ProviderError
from .popover import ConfirmDialog, Popover
from . import onboarding as onboarding_mod
from . import settings_dialog as settings_mod


class SessionBridge(QObject):
    """Worker -> UI thread: signals (auto queued cross-thread)."""

    state = Signal(str, str)
    step = Signal(object, str, str)
    reply = Signal(str)
    finish = Signal(str, str)
    voice_text = Signal(str)
    status_note = Signal(str)


class ConfirmBridge(QObject):
    ask = Signal(str)


class FreefallApp(QObject):
    def __init__(self, fake: bool = False) -> None:
        super().__init__()
        self.fake = fake
        self.settings = load_settings()
        self.stop_watch = safety.StopWatch()
        self.takeover = safety.Takeover(self.stop_watch)

        # Backends (fake in --fake / headless, real on Windows).
        if fake:
            from ..fakes import FakeCamera, FakeMic
            from ..input_backends import FakeInput
            self.camera = FakeCamera()
            self.recorder = FakeMic()
            self.input_backend = FakeInput()
        else:
            from ..capture import open_camera
            from ..audio import MicRecorder
            from ..input_backends import RealInput
            self.camera = open_camera()
            self.recorder = MicRecorder()
            self.input_backend = RealInput(self.takeover)

        # UI.
        self.overlay = CompanionOverlay()
        self.popover = Popover()
        self._wire_popover()

        # Worker thread + bridges.
        self._jobs: "queue.Queue" = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop,
                                        daemon=True)
        self._worker.start()
        self._bridge = SessionBridge()
        self._bridge.state.connect(self._on_state)
        self._bridge.step.connect(self._on_step)
        self._bridge.reply.connect(self._on_reply)
        self._bridge.finish.connect(self._on_finish)
        self._bridge.voice_text.connect(self._on_voice_text)
        self._bridge.status_note.connect(self._on_note)
        self._confirm_bridge = ConfirmBridge()
        self._confirm_bridge.ask.connect(self._show_confirm)
        self._confirm_event = threading.Event()
        self._confirm_result = False
        self._session_running = False

        # Hotkeys (needs a desktop; skipped in --fake).
        self.hotkeys = None
        if not fake:
            from ..hotkeys import HotkeyManager
            self.hotkeys = HotkeyManager(
                self.stop_watch, self.takeover,
                self._talk_start_safe, self._talk_stop_safe,
                self.settings.talk_hotkey)
            if not self.hotkeys.start():
                self.hotkeys = None

        # Tray.
        self.icon = QSystemTrayIcon(self._draw_icon())
        self.icon.setToolTip(f"{APP_NAME} - {self._provider_label()}")
        menu = QMenu()
        act_show = QAction("Show popover", self)
        act_show.triggered.connect(self.toggle_popover)
        menu.addAction(act_show)
        act_settings = QAction("Settings...", self)
        act_settings.triggered.connect(self.open_settings)
        menu.addAction(act_settings)
        act_onboard = QAction("Run onboarding again", self)
        act_onboard.triggered.connect(self.open_onboarding)
        menu.addAction(act_onboard)
        menu.addSeparator()
        act_quit = QAction("Quit", self)
        act_quit.triggered.connect(self.quit)
        menu.addAction(act_quit)
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._tray_activated)
        self.icon.show()

        self._sync_ui_from_settings()
        if not self.settings.onboarded:
            QTimer.singleShot(300, self.open_onboarding)

    # ---- wiring ---------------------------------------------------------------
    def _wire_popover(self) -> None:
        self.popover.ask_submitted.connect(self.ask)
        self.popover.stop_clicked.connect(self.stop)
        self.popover.mode_changed.connect(self.set_mode)
        self.popover.settings_requested.connect(self.open_settings)
        self.popover.onboarding_requested.connect(self.open_onboarding)
        self.popover.talk_pressed.connect(self._talk_start_safe)
        self.popover.talk_released.connect(self._talk_stop_safe)

    def _provider_label(self) -> str:
        p = self.settings.active()
        return p.describe() if p else "no endpoint set (run onboarding)"

    def _sync_ui_from_settings(self) -> None:
        self.popover.set_provider_label(self._provider_label())
        self.popover.set_mode(self.settings.mode)
        self.popover.set_drive_allowed(self.settings.allow_drive)
        self.icon.setToolTip(f"{APP_NAME} - {self._provider_label()}")

    # ---- tray -----------------------------------------------------------------
    def _draw_icon(self) -> QIcon:
        pix = QPixmap(32, 32)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor("#0ea5e9"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(4, 4, 24, 24)
        p.setBrush(QColor("#f8fafc"))
        p.drawEllipse(11, 11, 10, 10)
        p.setBrush(QColor("#0f172a"))
        p.drawEllipse(14, 14, 4, 4)
        p.end()
        return QIcon(pix)

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger,
                      QSystemTrayIcon.DoubleClick):
            self.toggle_popover()

    def toggle_popover(self) -> None:
        if self.popover.isVisible():
            self.popover.hide()
        else:
            self._place_popover()
            self.popover.show()
            self.popover.raise_()
            self.popover.focus_ask()

    def _place_popover(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        # Near the tray area (top-right) by default.
        x = avail.right() - self.popover.width() - 12
        y = avail.top() + 12
        try:
            geo = self.icon.geometry()  # works on Windows
            if geo.isValid():
                x = max(avail.left(), min(avail.right() - self.popover.width(),
                                          geo.x() - self.popover.width() / 2))
                y = min(avail.bottom() - self.popover.height(),
                        max(avail.top(), geo.y() + geo.height() + 8))
        except Exception:
            pass
        self.popover.move(int(x), int(y))

    # ---- onboarding / settings --------------------------------------------------
    def open_onboarding(self) -> None:
        new = onboarding_mod.run_onboarding(self.popover, self.settings)
        if new is None:
            if not self.settings.onboarded:
                self._on_note("Onboarding was cancelled: pick Demo or an "
                              "endpoint in Settings when you are ready.")
            return
        self.settings = new
        save_settings(self.settings)
        self._sync_ui_from_settings()

    def open_settings(self) -> None:
        dlg = settings_mod.SettingsDialog(self.popover, self.settings)
        dlg.applied.connect(self._settings_applied)
        if dlg.exec():
            self._settings_applied(self.settings)
            save_settings(self.settings)

    def _settings_applied(self, settings: Settings) -> None:
        self.settings = settings
        if self.hotkeys:
            self.hotkeys.talk_combo = parse_hotkey(self.settings.talk_hotkey)
        save_settings(self.settings)
        self._sync_ui_from_settings()

    # ---- ask / session ----------------------------------------------------------
    def ask(self, text: str) -> None:
        provider = self.settings.active()
        if provider is None:
            self.open_onboarding()
            return
        if self._session_running:
            self._on_note("One task at a time; stop the running one first.")
            return
        self.popover.clear_task()
        self._on_note(f"Screen -> {provider.describe()}")
        self._jobs.put(lambda: self._run_task(text, provider))

    def _run_task(self, text: str, provider: Provider) -> None:
        self._session_running = True
        if self.hotkeys:
            self.hotkeys.set_acting(self.settings.mode == "drive")
        try:
            session = TaskSession(
                text=text,
                provider=provider,
                camera=self.camera,
                input_backend=self.input_backend,
                overlay=self.overlay,
                mode=self.settings.mode,
                stop_watch=self.stop_watch,
                ui=self._session_ui,
                ask_before_risky=self.settings.ask_before_risky,
            )
            session.run()
        finally:
            self._session_running = False
            if self.hotkeys:
                self.hotkeys.set_acting(False)

    # ---- session UI bridge (worker thread calls these) ---------------------------
    def _confirmer(self, detail: str) -> bool:
        self._confirm_event.clear()
        self._confirm_result = False
        self._confirm_bridge.ask.emit(detail)
        # 35 s > the dialog's 30 s countdown; no answer means do not run.
        self._confirm_event.wait(35)
        return bool(self._confirm_result)

    @property
    def _session_ui(self):
        app = self
        class _UI:
            def on_state(self, state, note=""):
                app._bridge.state.emit(state, note)
            def on_step(self, cmd, status, note=""):
                app._bridge.step.emit(cmd, status, note)
            def on_reply(self, text):
                app._bridge.reply.emit(text)
            def on_confirm(self, detail):
                return app._confirmer(detail)
            def on_finish(self, summary, outcome):
                app._bridge.finish.emit(summary, outcome)
        return _UI()

    # ---- UI slots (Qt thread) ------------------------------------------------------
    def _on_state(self, state: str, note: str) -> None:
        self.overlay.set_state(state, note)
        self.popover.set_status(state, note)
        if state == "thinking" and not self.popover.isVisible():
            pass  # keep the overlay as the surface while hidden

    def _on_step(self, cmd, status: str, note: str) -> None:
        self.popover.add_step(cmd, status, note)

    def _on_reply(self, text: str) -> None:
        self.popover.set_reply(text)
        self.overlay.show_reply(text)
        if self.settings.speak_replies:
            self._speak(text)

    def _on_finish(self, summary: str, outcome: str) -> None:
        note = {"done": "done", "stopped": "stopped",
                "error": "failed", "instant": "instant command"}.get(
                    outcome, outcome)
        self.popover.set_status("done" if outcome != "error" else "error",
                                f"{note}: {summary}"[:120])
        self._speak_if_short(summary)

    def _on_note(self, note: str) -> None:
        self.popover.set_status("idle", note)

    def _on_voice_text(self, text: str) -> None:
        self.popover.send_text(text)

    def _speak(self, text: str) -> None:
        try:
            import pyttsx3  # optional
            engine = pyttsx3.init()
            engine.say(text)
            engine.runAndWait()
        except Exception:
            pass  # no voice available: replies stay written

    def _speak_if_short(self, summary: str) -> None:
        if self.settings.speak_replies and summary:
            self._speak(summary[:200])

    def _show_confirm(self, detail: str) -> None:
        dlg = ConfirmDialog(self.popover, detail)
        dlg.show_near_cursor()
        dlg.exec()
        self._confirm_result = dlg.result_value()
        self._confirm_event.set()

    # ---- voice / push to talk --------------------------------------------------------
    def _talk_start_safe(self) -> None:
        try:
            self._talk_start()
        except Exception as exc:
            self._on_note(f"microphone error: {exc}")

    def _talk_start(self) -> None:
        if self._session_running:
            self.stop_watch.stop("stopped: push to talk during a run")
            return
        stt = self.settings.stt
        if not stt.enabled:
            self._on_note("voice is off: enable it in Settings > Voice")
            return
        if not self.recorder.available() or not self.recorder.start():
            self._on_note("microphone unavailable")
            return
        self.overlay.set_state("listening", "listening...")
        self.popover.set_talking(True)

    def _talk_stop_safe(self) -> None:
        try:
            self._talk_stop()
        except Exception as exc:
            self._on_note(f"microphone error: {exc}")

    def _talk_stop(self) -> None:
        self.popover.set_talking(False)
        if not self.recorder.is_recording():
            return
        wav = self.recorder.stop()
        self.overlay.set_state("thinking", "transcribing...")
        if not wav:
            self._on_note("nothing recorded")
            self.overlay.set_state("idle")
            return
        stt = self.settings.stt

        def job():
            try:
                text = transcribe(stt, wav)
            except ProviderError as exc:
                self._bridge.status_note.emit(f"speech-to-text failed: {exc}")
                self._bridge.state.emit("idle", "")
                return
            if text:
                self._bridge.voice_text.emit(text)
            else:
                self._bridge.status_note.emit("nothing heard")
                self._bridge.state.emit("idle", "")

        self._jobs.put(job)

    # ---- worker -------------------------------------------------------------------
    def _worker_loop(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            try:
                job()
            except Exception:
                pass

    # ---- mode / stop / quit ----------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        if mode == "drive" and not self.settings.allow_drive:
            self._on_note("Drive mode needs its opt-in in Settings > Safety")
            return
        self.settings.mode = mode
        save_settings(self.settings)
        self.popover.set_mode(mode)
        self._on_note(f"mode: {mode}")

    def stop(self) -> None:
        if self._session_running:
            self.stop_watch.stop("stopped by the Stop button")
        else:
            self._on_note("nothing running")

    def quit(self) -> None:
        try:
            self.stop_watch.stop("quit")
            self._jobs.put(None)
            if self.hotkeys:
                self.hotkeys.stop()
            self.camera.close()
            try:
                self.input_backend.release_all()
            except Exception:
                pass
        finally:
            QApplication.quit()
