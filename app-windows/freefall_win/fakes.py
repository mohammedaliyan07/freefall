"""Fake backends for --fake mode and the tests: nothing is captured, no
pointer moves, no microphone opens. Same interfaces as the real ones, so
the whole session loop runs offline on any OS, like the repo's Rust fakes.
"""

from __future__ import annotations

import io
import time

from PIL import Image, ImageDraw

from .input_backends import FakeInput  # noqa: F401 - re-exported


class FakeCamera:
    """A synthetic 800x600 'screen' with a few drawn targets."""

    def __init__(self, size=(800, 600)) -> None:
        self.screen = size
        self.frame_size = size

    def size(self) -> tuple:
        return self.screen

    def frame(self) -> tuple:
        w, h = self.screen
        img = Image.new("RGB", (w, h), "#202430")
        d = ImageDraw.Draw(img)
        d.rectangle([20, 20, w - 20, 60], fill="#334155")
        d.text((32, 34), "Fake Windows desktop - Freefall test", fill="white")
        d.rectangle([40, 40, 220, 100], outline="#60a5fa", width=2)
        d.ellipse([w // 2 - 24, h // 2 - 24, w // 2 + 24, h // 2 + 24],
                  fill="#0ea5e9")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        return buf.getvalue(), w, h, time.time()

    def scale_to_screen(self, x, y) -> tuple:
        return int(x), int(y)

    def close(self) -> None:
        pass


class FakeMic:
    """Push-to-talk that returns a canned WAV buffer, no microphone."""

    def __init__(self) -> None:
        self._on = False

    def available(self) -> bool:
        return True

    def start(self) -> bool:
        self._on = True
        return True

    def is_recording(self) -> bool:
        return self._on

    def stop(self) -> bytes:
        self._on = False
        from .audio import wav_bytes
        # ~0.2 s of silence: the fake STT ignores it and returns its line.
        return wav_bytes(b"\x00\x00" * 3200)
