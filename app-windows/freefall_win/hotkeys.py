"""Global hotkeys and the user-input watch, via pynput.

- Push to talk: hold the talk shortcut (default Ctrl+Space); release ends
  the request. Works from any app.
- Esc twice within one second stops everything, in every mode.
- Takeover watch: while the agent drives the mouse or keyboard, real user
  input (mouse move, click, key press) stops the batch. The filter ignores
  events the agent itself injected (timestamps taken from the input
  backend, within a correlation window).

pynput is imported lazily: it needs a desktop (X on Linux), and the app
must import cleanly on headless machines and in --fake mode.
"""

from __future__ import annotations

import threading
import time

ESC_WINDOW = 1.0  # seconds between the two Esc presses

# pynput key names for the talk shortcut, e.g. "ctrl+space" -> {ctrl, space}
SPECIAL_KEYS = {
    "ctrl": "ctrl", "control": "ctrl",
    "shift": "shift",
    "alt": "alt", "option": "alt",
    "space": "space", "spacebar": "space",
    "esc": "esc", "escape": "esc",
    "enter": "enter", "return": "return",
    "tab": "tab",
    "win": "cmd", "windows": "cmd", "super": "cmd", "meta": "cmd",
}


def parse_hotkey(spec: str) -> frozenset:
    """'ctrl+space' -> {'ctrl', 'space'} (pynput key names)."""
    parts = []
    for tok in (spec or "").lower().split("+"):
        tok = tok.strip()
        if tok:
            parts.append(SPECIAL_KEYS.get(tok, tok))
    return frozenset(parts)


def _key_name(key) -> str | None:
    """A normalized name for a pynput key, or None."""
    name = getattr(key, "name", None)
    if name:
        return SPECIAL_KEYS.get(name, name.lower())
    char = getattr(key, "char", None)
    if char:
        return char.lower()
    return None


class HotkeyManager:
    """Runs the pynput listeners on their own threads."""

    def __init__(self, stop_watch, takeover, on_talk_start, on_talk_stop,
                 talk_spec: str = "ctrl+space") -> None:
        self._stop_watch = stop_watch
        self._takeover = takeover
        self._on_talk_start = on_talk_start
        self._on_talk_stop = on_talk_stop
        self.talk_combo = parse_hotkey(talk_spec)
        self._held: set[str] = set()
        self._talk_down = False
        self._esc_presses: list[float] = []
        self._esc_lock = threading.Lock()
        self._listener = None
        self._mouse_listener = None
        self._acting = False  # the session sets this while it drives input

    def start(self) -> bool:
        try:
            from pynput import keyboard, mouse
        except Exception:
            return False

        def on_press(key):
            name = _key_name(key)
            if name == "esc":
                self._esc_pressed()
            if name:
                self._held.add(name)
            if self._talk_down or self._held >= self.talk_combo:
                if self._held >= self.talk_combo and not self._talk_down:
                    self._talk_down = True
                    self._on_talk_start()
            elif self._acting:
                self._takeover.user_event(f"key {name}")

        def on_release(key):
            name = _key_name(key)
            if name:
                self._held.discard(name)
            if self._talk_down and name in self.talk_combo:
                self._talk_down = False
                self._on_talk_stop()

        def on_any_mouse(*_args):
            if self._acting:
                self._takeover.user_event("mouse")

        self._listener = keyboard.Listener(on_press=on_press,
                                           on_release=on_release)
        self._listener.daemon = True
        self._listener.start()
        self._mouse_listener = mouse.Listener(on_move=on_any_mouse,
                                              on_click=on_any_mouse,
                                              on_scroll=on_any_mouse)
        self._mouse_listener.daemon = True
        self._mouse_listener.start()
        return True

    def stop(self) -> None:
        for lst in (self._listener, self._mouse_listener):
            try:
                if lst:
                    lst.stop()
            except Exception:
                pass
        self._listener = None
        self._mouse_listener = None

    def set_acting(self, acting: bool) -> None:
        self._acting = acting

    # ---- internals ---------------------------------------------------------
    def _esc_pressed(self) -> None:
        now = time.monotonic()
        with self._esc_lock:
            self._esc_presses = [t for t in self._esc_presses
                                 if now - t <= ESC_WINDOW * 2]
            self._esc_presses.append(now)
            twice = (len(self._esc_presses) >= 2
                     and now - self._esc_presses[-2] <= ESC_WINDOW)
            if twice:
                self._esc_presses = []
        if twice:
            self._stop_watch.stop("Esc pressed twice")
