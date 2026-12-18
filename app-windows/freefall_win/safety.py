"""Safety: modes, the stop watch (Esc twice), risk rules and takeover.

Everything the model writes passes through this gate before anything runs:

- Dry-run (default): the plan is shown on the overlay, nothing is posted.
- Drive: the real mouse and keyboard, opt-in only, and your input wins:
  touching the mouse or keyboard stops the agent.
- Guide: explains and points on the overlay; every acting command is refused.

Esc twice within one second stops everything, in every mode. Actions that
cannot be undone (sending, deleting, payments, credentials) ask first with
a countdown confirmation.
"""

from __future__ import annotations

import re
import threading
import time
from enum import Enum


class Mode(str, Enum):
    DRY_RUN = "dry-run"
    DRIVE = "drive"
    GUIDE = "guide"

    @classmethod
    def default(cls) -> "Mode":
        return cls.DRY_RUN


class Stopped(Exception):
    """Raised by the executor when the session was stopped or taken over."""


class StopWatch:
    """Esc-twice stop, as a thread-safe event with a reason."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._reason = ""
        self._lock = threading.Lock()

    def stop(self, reason: str) -> None:
        with self._lock:
            if not self._event.is_set():
                self._reason = reason
        self._event.set()

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    def is_stopped(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout: float) -> bool:
        return self._event.wait(timeout)


# Patterns that ask for confirmation before acting: sending, deleting,
# paying and entering credentials - what you cannot undo.
RISKY_TEXT = re.compile(
    r"\b(send|sending|sent|delete|deleting|deleted|remove|removing|"
    r"pay|payment|paid|purchase|checkout|buy|buying|order|subscription|"
    r"password|passwd|credential|secret|token|api[_ ]key|otp|pin code|"
    r"login|log in|sign in|sign-in|withdraw|transfer)\b",
    re.IGNORECASE,
)
DESTRUCTIVE_KEYS = re.compile(
    r"(delete|del|backspace)", re.IGNORECASE)


def assess_risk(cmd, last_typed: str = "") -> str:
    """Return 'none' or 'confirm' for a command about to run in live modes.

    `cmd` is a commands.Command; `last_typed` is the text this task typed
    most recently, so pressing Enter after typing something risky asks.
    """
    if cmd.name == "type" and RISKY_TEXT.search(cmd.args.get("text", "")):
        return "confirm"
    if cmd.name == "press":
        combo = "+".join(cmd.args.get("combo", []))
        # Shift+Delete / Ctrl+Shift+Delete wipe a selection: ask first.
        has_delete = any(DESTRUCTIVE_KEYS.match(k) for k in cmd.args["combo"])
        has_modifier = any(k in ("ctrl", "shift", "alt", "win")
                           for k in cmd.args["combo"])
        if has_delete and has_modifier and "shift" in cmd.args["combo"]:
            return "confirm"
        if cmd.args["combo"][-1] in ("enter",) and RISKY_TEXT.search(last_typed):
            return "confirm"
    if cmd.name == "open":
        target = cmd.args.get("target", "")
        low = target.lower()
        if low.startswith(("http://", "https://")) and re.search(
                r"(pay|checkout|billing|account|login|signin)", low):
            return "confirm"
    return "none"


class Takeover:
    """User input wins: while the agent acts in Drive mode, real mouse or
    keyboard input stops the batch and releases held keys.

    The input backend reports the timestamps of its own injected events;
    a device event within the correlation window is the agent itself, not
    the user."""

    WINDOW = 0.35  # seconds after each of our injected events

    def __init__(self, stop_watch: StopWatch) -> None:
        self.stop_watch = stop_watch
        self.own_posts: list[float] = []
        self._lock = threading.Lock()

    def note_own_post(self) -> None:
        with self._lock:
            self.own_posts.append(time.monotonic())
            if len(self.own_posts) > 64:
                self.own_posts = self.own_posts[-64:]

    def user_event(self, kind: str) -> None:
        """Called by the hotkey listener thread for any device event."""
        now = time.monotonic()
        with self._lock:
            ours = any(now - t <= self.WINDOW for t in self.own_posts)
        if not ours:
            self.stop_watch.stop(f"user input ({kind})")


def count_esc_twice(presses: list[float], window: float = 1.0) -> bool:
    """True when the last two Esc presses fall inside one second."""
    if len(presses) < 2:
        return False
    return (presses[-1] - presses[-2]) <= window
