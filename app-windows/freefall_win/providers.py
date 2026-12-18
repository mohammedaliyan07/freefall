"""Model providers: thin streaming HTTP clients for custom endpoints.

No vendor SDKs. Two protocols cover every provider:

- openai-compatible: anything speaking /v1/chat/completions with images
  (OpenAI, OpenRouter, Ollama, LM Studio, vLLM, DeepSeek, Groq, or your
  own server). Paste the base URL that ends in /v1 - or a full
  /chat/completions URL.
- anthropic: /v1/messages with image blocks; base URL like
  https://api.anthropic.com or a compatible gateway.

The offline Demo provider is a scripted model: no key, no network, handy
for trying the app and for tests.

Streaming: replies arrive as SSE chunks; each complete line is yielded the
moment it is written, so the first command runs while the model is still
writing the second.
"""

from __future__ import annotations

import base64
import json
import re
import time

import requests

CONNECT_TIMEOUT = 10
READ_TIMEOUT = 300


class ProviderError(RuntimeError):
    """A provider call failed. The key is scrubbed from the message."""


def _scrub(text: str, key: str) -> str:
    if key and key in text:
        text = text.replace(key, "***")
    return text


def chat_completions_url(base_url: str) -> str:
    """Normalize a custom base URL to the chat/completions endpoint."""
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise ProviderError("no base URL set for this provider")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def messages_url(base_url: str) -> str:
    """Normalize an Anthropic-style base URL to the messages endpoint."""
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise ProviderError("no base URL set for this provider")
    if base.endswith("/messages"):
        return base
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


def _sse_lines(response):
    """Iterate SSE data payloads from a streamed response."""
    buf = ""
    for chunk in response.iter_content(chunk_size=None, decode_unicode=True):
        if not chunk:
            continue
        buf += chunk
        while "\n" in buf:
            line, buf = buf.split("\n", 1)
            line = line.strip()
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload and payload != "[DONE]":
                    yield payload


class OpenAICompatible:
    """Streaming chat completions with one image, for any custom endpoint."""

    KIND = "openai-compatible"

    def __init__(self, provider, system_prompt: str) -> None:
        self.base_url = provider.base_url or ""
        self.model = provider.model or ""
        self.key = provider.resolved_key or ""
        self.system_prompt = system_prompt

    def stream_lines(self, user_text: str, jpeg: bytes) -> "iter[str]":
        url = chat_completions_url(self.base_url)
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        image_b64 = base64.b64encode(jpeg).decode("ascii")
        body = {
            "model": self.model,
            "stream": True,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {
                        "url": f"data:image/jpeg;base64,{image_b64}"}},
                ]},
            ],
        }
        try:
            resp = requests.post(url, headers=headers, json=body,
                                 timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                                 stream=True)
        except requests.RequestException as exc:
            raise ProviderError(_scrub(str(exc), self.key)) from exc
        if resp.status_code >= 400:
            detail = resp.text[:400]
            raise ProviderError(
                _scrub(f"HTTP {resp.status_code}: {detail}", self.key))
        resp.encoding = "utf-8"  # SSE chunks decode as UTF-8
        return self._parse_stream(resp)

    def _parse_stream(self, resp):
        line = ""
        for payload in _sse_lines(resp):
            try:
                obj = json.loads(payload)
            except json.JSONDecodeError:
                continue
            for choice in obj.get("choices", []):
                delta = choice.get("delta") or {}
                piece = delta.get("content") or ""
                if piece:
                    line += piece
                    while "\n" in line:
                        complete, line = line.split("\n", 1)
                        if complete.strip():
                            yield complete.strip()
        if line.strip():
            yield line.strip()


class AnthropicCompatible:
    """Streaming /v1/messages with one image, for Anthropic-style endpoints."""

    KIND = "anthropic"

    def __init__(self, provider, system_prompt: str) -> None:
        self.base_url = provider.base_url or ""
        self.model = provider.model or ""
        self.key = provider.resolved_key or ""
        self.system_prompt = system_prompt

    def stream_lines(self, user_text: str, jpeg: bytes) -> "iter[str]":
        url = messages_url(self.base_url)
        headers = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
            "Accept": "text/event-stream",
        }
        if self.key:
            headers["x-api-key"] = self.key
        image_b64 = base64.b64encode(jpeg).decode("ascii")
        body = {
            "model": self.model,
            "max_tokens": 1024,
            "stream": True,
            "system": self.system_prompt,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image", "source": {
                        "type": "base64", "media_type": "image/jpeg",
                        "data": image_b64}},
                    {"type": "text", "text": user_text},
                ]},
            ],
        }
        try:
            resp = requests.post(url, headers=headers, json=body,
                                 timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                                 stream=True)
        except requests.RequestException as exc:
            raise ProviderError(_scrub(str(exc), self.key)) from exc
        if resp.status_code >= 400:
            detail = resp.text[:400]
            raise ProviderError(
                _scrub(f"HTTP {resp.status_code}: {detail}", self.key))
        resp.encoding = "utf-8"  # SSE chunks decode as UTF-8
        return self._parse_stream(resp)

    def _parse_stream(self, resp):
        line = ""
        for payload in _sse_lines(resp):
            try:
                obj = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if obj.get("type") == "content_block_delta":
                delta = obj.get("delta", {})
                # Anthropic: {"type":"text_delta","text":"..."} on delta.
                piece = delta.get("text", "") if delta.get("type") == \
                    "text_delta" else ""
                if piece:
                    line += piece
                    while "\n" in line:
                        complete, line = line.split("\n", 1)
                        if complete.strip():
                            yield complete.strip()
        if line.strip():
            yield line.strip()


class DemoModel:
    """A scripted offline model: no key, no network, deterministic output.

    It shows how the whole loop works: a few commands that place the
    companion on the screen, echo the request, and finish. If the requested
    click falls outside the screenshot, it uses the center instead.
    """

    KIND = "demo"

    def __init__(self, provider, system_prompt: str,
                 screen_size: tuple = (1920, 1080)) -> None:
        self.screen_w, self.screen_h = screen_size
        self.system_prompt = system_prompt

    def stream_lines(self, user_text: str, jpeg: bytes) -> "iter[str]":
        text = (user_text or "").lower()
        w, h = self.screen_w, self.screen_h
        cx, cy = w // 2, h // 2
        lines: list[str] = []
        if "scroll" in text:
            dy = -3 if "up" in text else 3
            lines.append(f"scroll {cx} {cy} 0 {dy}")
        else:
            x = min(w - 1, max(0, int(w * 0.5)))
            y = min(h - 1, max(0, int(h * 0.4)))
            lines.append(f"click {x} {y}")
            lines.append('type "hello from Freefall"')
        lines.append('say "Demo: this is a scripted dry run"')
        lines.append('done "demo finished"')
        for ln in lines:
            time.sleep(0.05)  # streaming feel
            yield ln


def make_backend(provider, system_prompt: str, screen_size: tuple = (1920, 1080)):
    """Build the right client for a configured provider."""
    kind = getattr(provider, "kind", "openai-compatible")
    if kind == "demo":
        return DemoModel(provider, system_prompt, screen_size)
    if kind == "anthropic":
        return AnthropicCompatible(provider, system_prompt)
    return OpenAICompatible(provider, system_prompt)


def is_url(text: str) -> bool:
    return bool(re.match(r"^[a-z][a-z0-9+.\-]*://", text, re.IGNORECASE)
                or re.match(r"^(https?:\.)?[^/]+\.[a-z]{2,}(/|$)", text,
                            re.IGNORECASE))
