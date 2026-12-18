"""Drive-mode input: the real mouse and keyboard via pyautogui.

Lazy imports: pyautogui needs a desktop (and X on Linux), so importing it
is deferred to the moment the app actually drives input. Every injected
event is reported to the Takeover filter so real user input can be told
apart from the agent's own posts.

pyautogui's failsafe stays ON: slam the pointer into a screen corner and
every drive-mode script aborts - a second stop beside Esc twice.
"""

from __future__ import annotations

import time

BUTTONS = {"left": "left", "right": "right", "middle": "middle"}
KEYS = {
    "ctrl": "ctrl", "shift": "shift", "alt": "alt", "win": "winleft",
    "enter": "enter", "tab": "tab", "esc": "esc", "space": "space",
    "backspace": "backspace", "delete": "delete", "home": "home", "end": "end",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "pageup": "pageup", "pagedown": "pagedown", "insert": "insert",
    "printscreen": "printscreen", "capslock": "capslock", "numlock": "numlock",
}
for _f in range(1, 13):
    KEYS[f"f{_f}"] = f"f{_f}"


class RealInput:
    """Real pointer and keyboard, for Drive mode."""

    def __init__(self, takeover=None) -> None:
        import pyautogui  # lazy
        pyautogui.PAUSE = 0.02
        # FAILSAFE stays True: corner slam aborts the agent.
        self._pag = pyautogui
        self._takeover = takeover
        self._held_keys: set[str] = set()
        self._held_mouse: str | None = None

    # Each injected event is noted so user input can be told apart.
    def _note(self):
        if self._takeover:
            self._takeover.note_own_post()

    def mouse_move(self, x, y):
        self._note(); self._pag.moveTo(int(x), int(y), _pause=False)

    def click(self, x, y, button="left", times=1):
        self._note()
        self._pag.click(int(x), int(y), clicks=int(times),
                        button=BUTTONS.get(button, "left"), _pause=False)

    def double_click(self, x, y, button="left"):
        self._note()
        self._pag.doubleClick(int(x), int(y), button=BUTTONS.get(button, "left"),
                              _pause=False)

    def drag(self, x1, y1, x2, y2):
        self._note()
        self._pag.moveTo(int(x1), int(y1), duration=0.15, _pause=False)
        self._note()
        self._pag.mouseDown(button="left", _pause=False)
        self._pag.moveTo(int(x2), int(y2), duration=0.35, _pause=False)
        self._pag.mouseUp(button="left", _pause=False)

    def scroll(self, x, y, dx, dy):
        self._note()
        self._pag.moveTo(int(x), int(y), _pause=False)
        if dy:
            self._pag.scroll(int(dy), _pause=False)   # positive = up
        if dx:
            self._pag.hscroll(int(dx), _pause=False)  # positive = right

    def type_text(self, text, stop_check=None):
        """One character at a time, checking for stop between characters."""
        for ch in text:
            if stop_check and stop_check():
                return False
            self._note()
            self._pag.typewrite(ch, interval=0.015, _pause=False)
        return True

    def press(self, combo):
        self._note()
        keys = [KEYS.get(k, k) for k in combo]
        self._pag.hotkey(*keys, _pause=False)

    def hold_key(self, key):
        if key in self._held_keys:
            return
        self._note()
        self._pag.keyDown(KEYS.get(key, key), _pause=False)
        self._held_keys.add(key)

    def release_key(self, key):
        if key in self._held_keys:
            self._held_keys.discard(key)
            self._note()
            self._pag.keyUp(KEYS.get(key, key), _pause=False)

    def hold_mouse(self, button="left"):
        if self._held_mouse:
            return
        self._note()
        self._pag.mouseDown(button=BUTTONS.get(button, "left"), _pause=False)
        self._held_mouse = button

    def release_mouse(self, button="left"):
        if self._held_mouse:
            self._note()
            self._pag.mouseUp(button=BUTTONS.get(button, "left"), _pause=False)
            self._held_mouse = None

    def release_all(self):
        """Let go of everything the agent holds (stop, takeover, exit)."""
        for key in list(self._held_keys):
            try:
                self.release_key(key)
            except Exception:
                pass
        if self._held_mouse:
            try:
                self.release_mouse(self._held_mouse)
            except Exception:
                pass

    def open_target(self, target: str):
        import os
        import webbrowser
        self._note()
        if target.startswith(("http://", "https://", "mailto:")):
            webbrowser.open(target)
            return True
        try:
            if os.name == "nt":
                os.startfile(target)  # noqa: S606 - app, folder or file
                return True
            if target.startswith(os.sep) or target.startswith("~"):
                webbrowser.open("file://" + os.path.expanduser(target))
                return True
            webbrowser.open(f"https://{target}")
            return True
        except OSError:
            return False


class FakeInput:
    """Records commands; touches nothing. Used by --fake and the tests."""

    def __init__(self) -> None:
        self.log: list[str] = []
        self.screen_size = (1920, 1080)
        self._held_keys: set = set()
        self._held_mouse = None

    def _rec(self, name, **kw):
        self.log.append((name, kw))
        return True

    def mouse_move(self, x, y): self._rec("move", x=x, y=y)
    def click(self, x, y, button="left", times=1):
        self._rec("click", x=x, y=y, button=button, times=times)
    def double_click(self, x, y, button="left"):
        self._rec("double", x=x, y=y, button=button)
    def drag(self, x1, y1, x2, y2):
        self._rec("drag", x1=x1, y1=y1, x2=x2, y2=y2)
    def scroll(self, x, y, dx, dy):
        self._rec("scroll", x=x, y=y, dx=dx, dy=dy)
    def type_text(self, text, stop_check=None):
        self._rec("type", text=text)
        return True
    def press(self, combo):
        self._rec("press", combo=list(combo))
    def hold_key(self, key):
        self._rec("hold", key=key)
        self._held_keys.add(key)
    def release_key(self, key):
        self._rec("release key", key=key)
        self._held_keys.discard(key)
    def hold_mouse(self, button="left"):
        self._rec("hold mouse", button=button)
        self._held_mouse = button
    def release_mouse(self, button="left"):
        self._rec("release mouse", button=button)
        self._held_mouse = None
    def release_all(self):
        if self._held_keys or self._held_mouse:
            self._rec("release all")
            self._held_keys = set()
            self._held_mouse = None
    def open_target(self, target):
        self._rec("open", target=target)
        return True
