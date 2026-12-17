"""The planner: builds the system prompt and streams command lines.

One screenshot and the request go to the model; the model writes one
command per line and each line runs the moment it is complete. Fresh
frames flow back each planning turn until the model writes `done`.
"""

from __future__ import annotations

from . import commands  # for the grammar doc
from .providers import make_backend

SYSTEM_PROMPT = """You are Freefall, a desktop agent for Windows. You see one \
screenshot of the user's screen and one request, and you reply with a short \
list of commands, exactly one per line, nothing else. No prose, no markdown \
fences, no explanations.

Commands you may write (coordinates are pixels in the screenshot you see):

move X Y
click X Y [left|right|middle] [xN]
double X Y
drag X1 Y1 X2 Y2
scroll X Y DX DY          (DX/DY in steps; positive DY scrolls down)
type "text"
press KEY[+KEY ...]       (keys: ctrl shift alt win enter tab esc space \
backspace delete home end up down left right pageup pagedown f1..f12, letters, digits)
hold KEY | release KEY
hold mouse [left|right|middle] | release mouse [left|right|middle]
wait MS
open "app name, folder or https URL"
say "short reply to the user"
done "summary"
point X Y "label"         (Guide mode: point at it, never act)

Rules:
- Coordinates must be inside the screenshot you see.
- Act in the app that is on screen; if the request needs a different app, \
open it first, then wait 500 ms before the next command.
- Type into the focused field; press enter only when a form is complete.
- Never type passwords or credentials the user did not spell out.
- Keep it short: the fewest commands that finish the request, then done.
- If you cannot do it from this screen, say "..." with the reason and done.
"""


def build_system_prompt(mode: str, screen_w: int, screen_h: int) -> str:
    extra = (
        f"\nCurrent mode: {mode}. Screen: {screen_w}x{screen_h} pixels. "
        "Coordinates are in that space."
    )
    if mode == "guide":
        extra += (
            "\nGuide mode: never write click, type, press, scroll, drag, hold, "
            "move or open; the app refuses them. Point with point X Y \"label\" "
            "and explain with say \"...\".")
    return SYSTEM_PROMPT + extra


class Planner:
    """Wraps a provider backend with the system prompt."""

    def __init__(self, provider, screen_size=(1920, 1080)) -> None:
        self.provider = provider
        self.screen_size = screen_size
        self._backend = None

    def start(self, mode: str) -> None:
        prompt = build_system_prompt(mode, *self.screen_size)
        self._backend = make_backend(self.provider, prompt, self.screen_size)

    def stream(self, user_text: str, jpeg: bytes):
        """Yield complete command lines as they arrive."""
        if self._backend is None:
            self.start("dry-run")
        yield from self._backend.stream_lines(user_text, jpeg)
