import os

from freefall_win.config import (Provider, Settings, SttConfig, config_path,
                                 load_settings, save_settings)
from freefall_win.providers import (DemoModel, ProviderError,
                                    chat_completions_url, messages_url)
from freefall_win.stt import transcriptions_url


def test_url_normalization():
    assert chat_completions_url("https://api.example.com/v1") == \
        "https://api.example.com/v1/chat/completions"
    assert chat_completions_url("https://api.example.com/v1/") == \
        "https://api.example.com/v1/chat/completions"
    assert chat_completions_url(
        "https://api.example.com/v1/chat/completions") == \
        "https://api.example.com/v1/chat/completions"
    assert chat_completions_url("http://127.0.0.1:11434") == \
        "http://127.0.0.1:11434/v1/chat/completions"
    assert messages_url("https://api.anthropic.com") == \
        "https://api.anthropic.com/v1/messages"
    assert messages_url("https://api.anthropic.com/v1/messages") == \
        "https://api.anthropic.com/v1/messages"
    assert transcriptions_url("https://api.example.com/v1") == \
        "https://api.example.com/v1/audio/transcriptions"
    assert transcriptions_url(
        "https://api.example.com/v1/audio/transcriptions") == \
        "https://api.example.com/v1/audio/transcriptions"


def test_url_requires_base():
    try:
        chat_completions_url("")
    except ProviderError:
        return
    raise AssertionError("empty base URL should raise")


def test_settings_roundtrip(tmp_path, monkeypatch):
    import freefall_win.config as cfg
    monkeypatch.setattr(cfg, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(cfg, "config_path",
                        lambda: tmp_path / "config.json")
    s = Settings()
    s.mode = "guide"
    s.allow_drive = True
    s.providers = [
        Provider(name="My custom API", kind="openai-compatible",
                 base_url="https://llm.internal/v1", model="my-model"),
        Provider(name="Demo", kind="demo"),
    ]
    s.active_provider = s.providers[0].id
    s.stt = SttConfig(enabled=True, base_url="https://stt.example/v1",
                      model="whisper-1", language="fr")
    save_settings(s)
    assert config_path().exists()
    loaded = load_settings()
    assert loaded.mode == "guide"
    assert loaded.allow_drive is True
    assert len(loaded.providers) == 2
    active = loaded.active()
    assert active.name == "My custom API"
    assert active.base_url == "https://llm.internal/v1"
    assert "key" not in loaded.to_dict()["providers"][0]
    assert loaded.stt.model == "whisper-1"
    assert loaded.stt.language == "fr"
    assert loaded.providers[1].kind == "demo"


def test_provider_key_from_env(monkeypatch):
    p = Provider(kind="openai-compatible", base_url="https://x/v1",
                 model="m", key_env="MY_KEY")
    monkeypatch.setenv("MY_KEY", "sk-test-123")
    assert p.resolved_key == "sk-test-123"
    monkeypatch.delenv("MY_KEY", raising=False)
    # Falls back to the credential store (empty in the sandbox).
    assert p.resolved_key == ""


def test_demo_model_scripted():
    demo = DemoModel(None, "system", screen_size=(800, 600))
    lines = list(demo.stream_lines("find the search field", b"jpeg"))
    assert lines[0].startswith("click ")
    x, y = lines[0].split()[1:3]
    assert 0 <= int(x) < 800 and 0 <= int(y) < 600
    assert 'type "hello from Freefall"' in lines
    assert lines[-1].startswith("done ")
    assert any(l.startswith('say ') for l in lines)


def test_demo_model_scroll_variant():
    demo = DemoModel(None, "system", screen_size=(800, 600))
    lines = list(demo.stream_lines("please scroll down", b"jpeg"))
    assert lines[0].startswith("scroll ")
