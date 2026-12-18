"""Microphone capture for push to talk: 16 kHz mono PCM into a WAV buffer.

The microphone is only opened while the talk shortcut is held, like the
macOS app. sounddevice is imported lazily so the app runs where no audio
device exists (CI, remote desktops, --fake).
"""

from __future__ import annotations

import io
import wave
import threading

SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"


class MicRecorder:
    """Hold-to-record: start() opens the stream, stop() closes it and
    returns the recorded WAV bytes."""

    def __init__(self) -> None:
        self._stream = None
        self._lock = threading.Lock()
        self._chunks: list[bytes] = []

    def available(self) -> bool:
        try:
            import sounddevice  # noqa: F401
            return True
        except Exception:
            return False

    def start(self) -> bool:
        """Open the microphone. Returns False if it cannot be opened."""
        import sounddevice
        try:
            self._chunks = []
            with self._lock:
                self._stream = sounddevice.InputStream(
                    samplerate=SAMPLE_RATE, channels=CHANNELS, dtype=DTYPE,
                    callback=self._on_audio)
                self._stream.start()
            return True
        except Exception:
            self._stream = None
            return False

    def _on_audio(self, indata, frames, time_info, status) -> None:
        with self._lock:
            self._chunks.append(bytes(indata))

    def is_recording(self) -> bool:
        return self._stream is not None

    def stop(self) -> bytes:
        """Close the stream and return WAV bytes (empty if too short)."""
        if not self._stream:
            return b""
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass
        self._stream = None
        with self._lock:
            pcm = b"".join(self._chunks)
            self._chunks = []
        if len(pcm) < SAMPLE_RATE // 10:  # under ~100 ms: not a request
            return b""
        return wav_bytes(pcm)


def wav_bytes(pcm: bytes) -> bytes:
    """Wrap raw 16-bit mono PCM at 16 kHz in a WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return buf.getvalue()
