"""Speech to text over an OpenAI-compatible /audio/transcriptions endpoint.

Send the base URL (ends in /v1, or a full .../audio/transcriptions URL),
your key and your transcription model - OpenAI (whisper-1,
gpt-4o-mini-transcribe), Groq, whisper.cpp's OpenAI-compatible server,
or your own gateway. Nothing is hardcoded to one vendor.
"""

from __future__ import annotations

import requests

from .providers import ProviderError, _scrub

CONNECT_TIMEOUT = 10
READ_TIMEOUT = 120


def transcriptions_url(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise ProviderError("no speech-to-text endpoint set")
    if base.endswith("/audio/transcriptions"):
        return base
    if base.endswith("/v1"):
        return base + "/audio/transcriptions"
    return base + "/v1/audio/transcriptions"


def transcribe(stt, wav_bytes: bytes) -> str:
    """Transcribe a WAV buffer and return the text. Raises ProviderError."""
    if not stt.model:
        raise ProviderError("no speech-to-text model set")
    url = transcriptions_url(stt.base_url)
    headers = {}
    key = stt.resolved_key
    if key:
        headers["Authorization"] = f"Bearer {key}"
    files = {"file": ("talk.wav", wav_bytes, "audio/wav")}
    data = {"model": stt.model}
    if getattr(stt, "language", ""):
        data["language"] = stt.language
    try:
        resp = requests.post(url, headers=headers, files=files, data=data,
                             timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
    except requests.RequestException as exc:
        raise ProviderError(_scrub(str(exc), key)) from exc
    if resp.status_code >= 400:
        raise ProviderError(_scrub(
            f"HTTP {resp.status_code}: {resp.text[:300]}", key))
    try:
        body = resp.json()
    except ValueError:
        raise ProviderError("speech-to-text returned a non-JSON reply")
    if isinstance(body, dict) and body.get("text"):
        return body["text"].strip()
    if isinstance(body, dict) and body.get("error"):
        raise ProviderError(_scrub(str(body["error"])[:300], key))
    raise ProviderError("speech-to-text returned no text")
