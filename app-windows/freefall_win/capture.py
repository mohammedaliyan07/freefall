"""Screen capture: the primary monitor, downscaled, as JPEG.

mss captures physical pixels (per-monitor DPI aware on Windows when the
process is DPI aware, which main.py requests). The frame is downscaled to
1920 px wide at most, JPEG-encoded and timestamped. Coordinates the model
picks in the (possibly downscaled) screenshot are mapped back to real
screen pixels by the executor before acting.
"""

from __future__ import annotations

import io
import time

from PIL import Image

MAX_WIDTH = 1920
JPEG_QUALITY = 70


class ScreenCamera:
    """Captures the primary monitor as downscaled JPEG frames."""

    def __init__(self, monitor_index: int = 1) -> None:
        import mss  # lazy: needs a desktop session
        self._mss = mss.mss()
        monitors = self._mss.monitors
        # monitors[0] is the whole virtual desktop; 1 is the primary.
        idx = monitor_index if len(monitors) > monitor_index else 0
        self.monitor = monitors[idx]
        self.frame_size = (self.monitor["width"], self.monitor["height"])

    def size(self) -> tuple:
        """Physical screen size."""
        return self.monitor["width"], self.monitor["height"]

    def frame(self) -> tuple:
        """Capture now; returns (jpeg_bytes, fw, fh, timestamp).

        fw/fh are the size of the JPEG the model will see (after
        downscaling). The executor maps those pixels back to the screen.
        """
        shot = self._mss.grab(self.monitor)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if img.size[0] > MAX_WIDTH:
            nh = int(img.size[1] * MAX_WIDTH / img.size[0])
            img = img.resize((MAX_WIDTH, nh), Image.LANCZOS)
        self.frame_size = img.size
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=JPEG_QUALITY)
        return buf.getvalue(), img.size[0], img.size[1], time.time()

    def scale_to_screen(self, x: int, y: int) -> tuple:
        """Map a coordinate in the downscaled screenshot to screen pixels."""
        sw, sh = self.size()
        fw, fh = self.frame_size
        if fw == sw and fh == sh:
            return int(x), int(y)
        return int(x * sw / fw), int(y * sh / fh)

    def close(self) -> None:
        try:
            self._mss.close()
        except Exception:
            pass


def open_camera() -> ScreenCamera:
    """Open the real screen camera (needs a desktop session)."""
    return ScreenCamera()
