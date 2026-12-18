"""Command grammar: parse and validate one command line.

The planner model writes one command per line, exactly like Freefall on
macOS. Each complete line is parsed, validated and executed the moment it
arrives. Anything that does not parse is skipped and reported, never run.

Grammar (Windows keys: ctrl, shift, alt, win):

    move X Y                          move the pointer (dry-run shows it only)
    click X Y [left|right|middle] [xN]
    double X Y
    drag X1 Y1 X2 Y2
    scroll X Y DX DY                  scroll at X Y by DX DY steps
    type "text"
    press KEY[+KEY ...]               e.g. press ctrl+t, press enter
    hold KEY | release KEY
    hold mouse [left|right|middle] | release mouse [left|right|middle]
    wait MS
    say "short reply"
    done ["summary"]
    open "name-or-url"                app, folder or https URL
    point X Y ["label"]               Guide mode: show, never act

Coordinates are screenshot pixels; the executor maps them to screen points.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Keys the executor accepts, mapped to what the input backend uses.
KEY_ALIASES = {
    "ctrl": "ctrl", "control": "ctrl",
    "shift": "shift",
    "alt": "alt", "option": "alt",
    "win": "win", "windows": "win", "meta": "win", "super": "win", "cmd": "win",
    "enter": "enter", "return": "enter",
    "tab": "tab", "esc": "esc", "escape": "esc", "space": "space",
    "backspace": "backspace", "delete": "delete", "del": "delete",
    "home": "home", "end": "end",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "pageup": "pageup", "pgup": "pageup",
    "pagedown": "pagedown", "pgdn": "pagedown", "pgdown": "pagedown",
    "insert": "insert", "printscreen": "printscreen", "printscr": "printscreen",
    "capslock": "capslock", "numlock": "numlock",
}
for _f in range(1, 13):
    KEY_ALIASES[f"f{_f}"] = f"f{_f}"
# Single characters a-z 0-9 are valid keys too.

BUTTONS = ("left", "right", "middle")


class CommandError(ValueError):
    """A line that is not valid command syntax; the line is skipped."""


@dataclass
class Command:
    name: str
    raw: str
    args: dict = field(default_factory=dict)

    def acting(self) -> bool:
        """True when the command drives pointer, keyboard or opens things."""
        return self.name in (
            "move", "click", "double", "drag", "scroll",
            "type", "press", "hold", "open",
        )


def _tokenize(line: str) -> list[str]:
    """Split on whitespace, honouring double-quoted runs with backslash
    escapes. A quoted token keeps the quotes removed, quotes kept in args."""
    tokens: list[str] = []
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch.isspace():
            i += 1
            continue
        if ch == '"':
            buf = []
            i += 1
            while i < n and line[i] != '"':
                if line[i] == "\\" and i + 1 < n and line[i + 1] in ('"', "\\"):
                    buf.append(line[i + 1])
                    i += 2
                else:
                    buf.append(line[i])
                    i += 1
            if i >= n:
                raise CommandError("unterminated quoted string")
            i += 1  # closing quote
            tokens.append('"' + "".join(buf) + '"')
        else:
            j = i
            while j < n and not line[j].isspace():
                j += 1
            tokens.append(line[i:j])
            i = j
    return tokens


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        return token[1:-1]
    return token


def _int(token: str) -> int:
    try:
        return int(token)
    except ValueError:
        raise CommandError(f"expected a number, got {token!r}")


def _norm_key(token: str) -> str:
    low = token.lower()
    if low in KEY_ALIASES:
        return KEY_ALIASES[low]
    if len(low) == 1 and (low.isalnum() or low in "-_=.,/\\;:'[]`"):
        return low
    raise CommandError(f"unknown key {token!r}")


def parse_line(line: str) -> Command:
    """Parse one planner line into a Command, or raise CommandError."""
    line = line.strip()
    if not line or line.startswith("#"):
        raise CommandError("empty")
    tokens = _tokenize(line)
    head = tokens[0].lower()

    def need(count: int, what: str):
        if len(tokens) - 1 < count:
            raise CommandError(f"{head}: missing {what}")

    if head == "move":
        need(2, "X Y")
        return Command(head, line, {"x": _int(tokens[1]), "y": _int(tokens[2])})

    if head in ("click", "double"):
        need(2, "X Y")
        args = {"x": _int(tokens[1]), "y": _int(tokens[2]),
                "button": "left", "times": 1}
        for tok in tokens[3:]:
            tl = tok.lower()
            if tl in BUTTONS:
                args["button"] = tl
            elif tl.startswith("x") and tl[1:].isdigit():
                args["times"] = max(1, min(10, int(tl[1:])))
            else:
                raise CommandError(f"{head}: unexpected {tok!r}")
        if head == "double":
            args["times"] = max(2, args["times"])
        return Command(head, line, args)

    if head == "drag":
        need(4, "X1 Y1 X2 Y2")
        return Command(head, line, {
            "x1": _int(tokens[1]), "y1": _int(tokens[2]),
            "x2": _int(tokens[3]), "y2": _int(tokens[4])})

    if head == "scroll":
        need(4, "X Y DX DY")
        return Command(head, line, {
            "x": _int(tokens[1]), "y": _int(tokens[2]),
            "dx": _int(tokens[3]), "dy": _int(tokens[4])})

    if head == "type":
        need(1, '"text"')
        text = " ".join(tokens[1:])  # keep interior spacing of the quoted run
        if not (text.startswith('"') and text.endswith('"')):
            raise CommandError('type: text must be in double quotes')
        return Command(head, line, {"text": text[1:-1]})

    if head == "press":
        need(1, "KEY")
        for tok in tokens[1:]:
            if tok.endswith("+") or tok.startswith("+"):
                raise CommandError(f"press: malformed combo {tok!r}")
        parts = [p for tok in tokens[1:] for p in tok.split("+") if p]
        if not parts:
            raise CommandError("press: no keys")
        combo = [_norm_key(p) for p in parts]
        return Command(head, line, {"combo": combo})

    if head in ("hold", "release"):
        if len(tokens) < 2:
            raise CommandError(f"{head}: needs a key or 'mouse'")
        if tokens[1].lower() == "mouse":
            button = tokens[2].lower() if len(tokens) > 2 else "left"
            if button not in BUTTONS:
                raise CommandError(f"{head} mouse: unknown button {button!r}")
            return Command(head, line, {"mouse_button": button})
        if len(tokens) > 2:
            raise CommandError(f"{head}: one key at a time, use press for combos")
        return Command(head, line, {"key": _norm_key(tokens[1])})

    if head == "wait":
        need(1, "MS")
        ms = _int(tokens[1])
        if ms < 0 or ms > 60000:
            raise CommandError("wait: milliseconds out of range")
        return Command(head, line, {"ms": ms})

    if head == "say":
        need(1, '"text"')
        text = " ".join(tokens[1:])
        if not (text.startswith('"') and text.endswith('"')):
            raise CommandError('say: text must be in double quotes')
        return Command(head, line, {"text": text[1:-1]})

    if head == "done":
        summary = _unquote(" ".join(tokens[1:])) if len(tokens) > 1 else ""
        return Command(head, line, {"summary": summary})

    if head == "open":
        need(1, '"target"')
        target = " ".join(tokens[1:])
        if not (target.startswith('"') and target.endswith('"')):
            raise CommandError('open: target must be in double quotes')
        return Command(head, line, {"target": target[1:-1]})

    if head == "point":
        need(2, "X Y")
        label = _unquote(" ".join(tokens[3:])) if len(tokens) > 3 else ""
        return Command(head, line, {
            "x": _int(tokens[1]), "y": _int(tokens[2]), "label": label})

    raise CommandError(f"unknown command {tokens[0]!r}")


def parse_reply(text: str):
    """Yield (Command, line) for each parseable line of a model reply,
    skipping invalid lines with (None, line) so the caller can report them."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            yield parse_line(line), line
        except CommandError:
            yield None, line
