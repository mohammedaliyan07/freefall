"""Instant commands: phrases matched before any model call.

"scroll down", "next tab", "press ctrl+t", "click", "open example.com" run
in about a millisecond with no key, no network and no model, through the
same safety gate and mode as everything else. Anything else goes to the
planner. Windows keys: ctrl instead of cmd.
"""

from __future__ import annotations

import re

from . import commands as C

STOP = "__stop__"  # not a command line: stop everything at once


def _scroll(dy: int, dx: int = 0, bit: bool = False):
    if bit:
        dy = dy // 4 or 1
    return f"scroll {{x}} {{y}} {dx} {dy}"


def match(text: str, screen_w: int, screen_h: int, pointer=(0, 0)):
    """Return a list of command lines for an instant phrase, or None.

    Coordinates for scroll/click use the pointer position, given by the
    caller (the popover passes the current pointer; push-to-talk uses the
    pointer at release time). `{x}` and `{y}` are substituted here.
    """
    orig = text.strip()
    t = orig.lower().rstrip(" .!?")
    if not t:
        return None
    px, py = int(pointer[0]), int(pointer[1])

    def sub(lines):
        return [ln.replace("{x}", str(px)).replace("{y}", str(py))
                .replace("{w}", str(screen_w)).replace("{h}", str(screen_h))
                for ln in lines]

    # Stop phrases.
    if t in ("stop", "never mind", "nevermind", "cancel", "quit it",
             "stop it", "abort"):
        return [STOP]

    # Scroll phrases.
    m = re.fullmatch(r"scroll (up|down)(?: (\d+))?", t)
    if m:
        n = int(m.group(2) or 3)
        dy = -n if m.group(1) == "up" else n
        return sub([_scroll(dy)])
    if re.fullmatch(r"scroll (up|down) a bit|scroll (up|down) a little", t):
        m2 = re.search(r"(up|down)", t)
        dy = -1 if m2.group(1) == "up" else 1
        return sub([_scroll(dy)])
    m = re.fullmatch(r"scroll (left|right)(?: (\d+))?", t)
    if m:
        n = int(m.group(2) or 3)
        dx = -n if m.group(1) == "left" else n
        return sub([_scroll(0, dx)])

    # Tabs and zoom.
    if t in ("next tab", "next tab please"):
        return ["press ctrl+tab"]
    if t in ("previous tab", "prev tab", "last tab"):
        return ["press ctrl+shift+tab"]
    if t == "zoom in":
        return ["press ctrl+="]
    if t == "zoom out":
        return ["press ctrl+-"]

    # Press X passes straight through.
    m = re.fullmatch(r"press ([a-z0-9+_\[\]\-]+)", t)
    if m:
        combo = "+".join(k for k in m.group(1).split("+") if k)
        return [f"press {combo}"]

    # Clicks at the pointer.
    if t == "click":
        return sub(["click {x} {y}"])
    if t in ("double click", "double-click"):
        return sub(["double {x} {y}"])
    if t in ("right click", "right-click"):
        return sub(["click {x} {y} right"])

    # type X - a quoted phrase or one plain word.
    m = re.fullmatch(r'type\s+"([^"]{1,120})"|type\s+(\w+)', orig)
    if m:
        body = m.group(1) if m.group(1) is not None else m.group(2)
        return [f'type "{body.strip()}"']

    # open X - one word: an app name, a domain or a URL. Anything with
    # spaces goes to the model, like "open notepad and type hello".
    m = re.fullmatch(r"open\s+(\S+)", orig)
    if m:
        target = m.group(1).strip('"')
        if "." in target and re.match(
                r"^[a-z0-9_-]+(\.[a-z0-9_-]+)+(/\S*)?$", target.lower()):
            if not re.match(r"^[a-z]+:", target.lower()):
                target = f"https://{target}"
        return [f'open "{target}"']

    return None


def match_repeat(last_scroll: tuple | None):
    """'again' / 'a little more': repeat the last scroll within 15 seconds."""
    if not last_scroll:
        return None
    line, ts = last_scroll
    import time
    if time.time() - ts > 15:
        return None
    return [line]


def parse_for_instant(text: str, screen_w: int, screen_h: int, pointer=(0, 0)):
    """Match a phrase and return parsed Commands (and STOP sentinel)."""
    lines = match(text, screen_w, screen_h, pointer)
    if lines is None:
        return None, []
    if lines == [STOP]:
        return STOP, []
    cmds = []
    for ln in lines:
        try:
            cmds.append(C.parse_line(ln))
        except C.CommandError:
            return None, []
    return True, cmds
