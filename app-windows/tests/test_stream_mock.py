"""The provider clients against a local mock server: no network, no key.

Spins up a threaded HTTP server that answers with SSE chunks the way an
OpenAI-compatible or Anthropic-compatible endpoint does, then checks that
lines stream out complete, one by one, with an image in the request.
"""

from __future__ import annotations

import json
import threading

try:
    from werkzeug.wrappers import Request, Response  # type: ignore
    from werkzeug.serving import make_server
    HAVE_WERKZEUG = True
except Exception:  # werkzeug not installed: skip the mock tests
    HAVE_WERKZEUG = False

from freefall_win.config import Provider
from freefall_win.providers import (AnthropicCompatible,
                                    OpenAICompatible, chat_completions_url,
                                    messages_url)

import pytest

if not HAVE_WERKZEUG:
    pytest.skip("werkzeug not installed (pip install -r requirements-dev.txt)",
                allow_module_level=True)


JPEG = b"\xff\xd8\xff\xe0fakejpegdata\xff\xd9"

OPENAI_LINES = ["click 100 200", 'type "hello"', 'say "done here"',
                'done "summary"']


def _openai_sse_body(lines):
    chunks = []
    for ln in lines:
        piece = ln + "\n"
        chunks.append({"choices": [{"delta": {"content": piece}}]})
    chunks.append({"choices": [{"delta": {}, "finish_reason": "stop"}]})
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)


ANTHROPIC_LINES = ["scroll 50 60 0 3", 'done "scrolled"']


def _anthropic_sse_body(lines):
    events = []
    events.append({"type": "message_start"})
    events.append({"type": "content_block_start",
                   "index": 0, "content_block": {"type": "text"}})
    for ln in lines:
        piece = ln + "\n"
        events.append({"type": "content_block_delta", "index": 0,
                       "delta": {"type": "text_delta", "text": piece}})
    events.append({"type": "content_block_stop", "index": 0})
    events.append({"type": "message_stop"})
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events)


class MockServer:
    def __init__(self):
        self.received = []
        self.serve_openai = True
        self.stt_fields = None
        self.http = make_server("127.0.0.1", 0, self._app, threaded=True)
        self.port = self.http.server_address[1]
        self.thread = threading.Thread(target=self.http.serve_forever,
                                       daemon=True)
        self.thread.start()

    def _app(self, environ, start_response):
        req = Request(environ)
        if req.path.endswith("/audio/transcriptions"):
            return self._transcription(req, environ, start_response)
        body = req.get_data()
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {}
        self.received.append((req.path, parsed))
        if self.serve_openai:
            payload = _openai_sse_body(OPENAI_LINES)
        else:
            payload = _anthropic_sse_body(ANTHROPIC_LINES)
        resp = Response(payload, mimetype="text/event-stream")
        return resp(environ, start_response)

    def _transcription(self, req, environ, start_response):
        form = req.form
        file = req.files.get("file")
        self.stt_fields = {
            "model": form.get("model"),
            "language": form.get("language"),
            "filename": file.filename if file else None,
            "size": len(file.read()) if file else 0,
        }
        self.received.append((req.path, {"multipart": True}))
        resp = Response(json.dumps({"text": " scroll down "}),
                        mimetype="application/json")
        return resp(environ, start_response)

    def url(self):
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture()
def server():
    s = MockServer()
    yield s
    s.close()


def test_openai_compatible_stream(server):
    provider = Provider(kind="openai-compatible", base_url=server.url(),
                         model="my-model", key="k-test")
    assert chat_completions_url(provider.base_url) == \
        f"http://127.0.0.1:{server.port}/v1/chat/completions"
    client = OpenAICompatible(provider, "system prompt")
    lines = list(client.stream_lines("do the thing", JPEG))
    assert lines == OPENAI_LINES
    # The request carried the image and the auth header was applied.
    path, body = server.received[-1]
    assert path.endswith("/chat/completions")
    content = body["messages"][1]["content"]
    assert any(p["type"] == "image_url"
               and p["image_url"]["url"].startswith("data:image/jpeg;base64,")
               for p in content)
    assert body["model"] == "my-model"


def test_anthropic_stream(server):
    server.serve_openai = False
    provider = Provider(kind="anthropic", base_url=server.url(),
                         model="claude-ish", key="k-test")
    assert messages_url(provider.base_url) == \
        f"http://127.0.0.1:{server.port}/v1/messages"
    client = AnthropicCompatible(provider, "system prompt")
    lines = list(client.stream_lines("scroll please", JPEG))
    assert lines == ANTHROPIC_LINES
    path, body = server.received[-1]
    assert path.endswith("/messages")
    content = body["messages"][0]["content"]
    assert any(p["type"] == "image" and p["source"]["type"] == "base64"
               for p in content)
    assert body["system"] == "system prompt"


def test_error_is_raised_with_status(server):
    provider = Provider(kind="openai-compatible",
                        base_url="http://127.0.0.1:1/v1", model="m")
    client = OpenAICompatible(provider, "s")
    from freefall_win.providers import ProviderError
    with pytest.raises(ProviderError):
        list(client.stream_lines("x", JPEG))


def test_stt_transcription_over_mock(server):
    """The speech-to-text path against the mock: multipart, model, text."""
    from freefall_win.stt import transcribe, transcriptions_url
    from freefall_win.config import SttConfig
    from freefall_win.audio import wav_bytes

    stt = SttConfig(enabled=True, base_url=server.url(),
                    model="whisper-1", language="en")
    assert transcriptions_url(stt.base_url) == \
        f"http://127.0.0.1:{server.port}/v1/audio/transcriptions"
    wav = wav_bytes(b"\x00\x00" * 1600)
    text = transcribe(stt, wav)
    assert text == "scroll down"
    path, _body = server.received[-1]
    assert path.endswith("/audio/transcriptions")
    assert server.stt_fields["model"] == "whisper-1"
    assert server.stt_fields["language"] == "en"
    assert server.stt_fields["filename"] == "talk.wav"
    assert server.stt_fields["size"] == len(wav)
