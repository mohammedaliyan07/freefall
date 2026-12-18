"""Settings and model provider configuration, saved as JSON.

Providers are fully custom: pick a kind (OpenAI-compatible or
Anthropic-compatible), your own base URL, your own model name and your own
key. Presets (OpenRouter, OpenAI, Anthropic, Ollama, LM Studio) only
pre-fill the base URL; there is no default model. The offline Demo model
needs no endpoint at all.

Keys are stored in the system credential store (Windows Credential
Manager via keyring) and never written to the config file. If keyring is
unavailable, keys live only in memory and the UI asks for them again.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

from . import KEYRING_SERVICE

try:  # optional
    import keyring
    if not keyring.get_keyring():
        keyring = None
except Exception:
    keyring = None


PROVIDER_KINDS = ("openai-compatible", "anthropic", "demo")

PRESET_BASE_URLS = {
    "OpenRouter": "https://openrouter.ai/api/v1",
    "OpenAI": "https://api.openai.com/v1",
    "Anthropic": "https://api.anthropic.com",
    "Ollama (local)": "http://127.0.0.1:11434/v1",
    "LM Studio (local)": "http://127.0.0.1:1234/v1",
}


@dataclass
class Provider:
    """One custom model endpoint."""
    id: str = ""
    name: str = "Custom API"
    kind: str = "openai-compatible"        # openai-compatible | anthropic | demo
    base_url: str = ""
    model: str = ""
    key_env: str = ""                        # read the key from this env var
    # never serialized: the key in memory only
    key: str = field(default="", repr=False)

    def __post_init__(self):
        if not self.id:
            self.id = uuid.uuid4().hex[:8]

    @property
    def resolved_key(self) -> str:
        if self.key:
            return self.key
        if self.key_env and os.environ.get(self.key_env):
            return os.environ[self.key_env]
        return load_key(self.id)

    def describe(self) -> str:
        if self.kind == "demo":
            return "Demo (offline, no key)"
        where = self.base_url or "(no endpoint)"
        model = self.model or "(no model set)"
        return f"{model} @ {where}"


@dataclass
class SttConfig:
    enabled: bool = False
    base_url: str = "https://api.openai.com/v1"
    model: str = ""                          # e.g. whisper-1, gpt-4o-mini-transcribe
    language: str = ""                       # ISO 639-1 or empty for auto
    key_env: str = ""                        # optional env var for the key
    key: str = field(default="", repr=False)

    @property
    def resolved_key(self) -> str:
        if self.key:
            return self.key
        if self.key_env and os.environ.get(self.key_env):
            return os.environ[self.key_env]
        return load_key("stt")


@dataclass
class Settings:
    mode: str = "dry-run"
    allow_drive: bool = False                 # Drive needs its own opt-in
    ask_before_risky: bool = True
    speak_replies: bool = False
    talk_hotkey: str = "ctrl+space"           # hold to talk
    providers: list = field(default_factory=list)
    active_provider: str = ""                 # provider id
    stt: SttConfig = field(default_factory=SttConfig)
    onboarded: bool = False

    # ---- persistence -------------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("stt")
        d["stt"] = asdict(self.stt)
        for p in d["providers"]:
            p.pop("key", None)
        d["stt"].pop("key", None)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Settings":
        s = cls()
        s.mode = d.get("mode", s.mode)
        s.allow_drive = bool(d.get("allow_drive", False))
        s.ask_before_risky = bool(d.get("ask_before_risky", True))
        s.speak_replies = bool(d.get("speak_replies", False))
        s.talk_hotkey = d.get("talk_hotkey", s.talk_hotkey)
        s.onboarded = bool(d.get("onboarded", False))
        s.providers = [Provider(**p) for p in d.get("providers", [])]
        s.active_provider = d.get("active_provider", "")
        stt = d.get("stt", {}) or {}
        s.stt = SttConfig(
            enabled=bool(stt.get("enabled", False)),
            base_url=stt.get("base_url", s.stt.base_url),
            model=stt.get("model", ""),
            language=stt.get("language", ""),
            key_env=stt.get("key_env", ""),
        )
        return s

    def active(self) -> Provider | None:
        for p in self.providers:
            if p.id == self.active_provider:
                return p
        return None

    def set_provider_key(self, provider: Provider, key: str) -> None:
        save_key(provider.id, key)
        provider.key = key

    # ---- convenience -------------------------------------------------------
    def add_or_update_provider(self, p: Provider) -> None:
        for i, existing in enumerate(self.providers):
            if existing.id == p.id:
                self.providers[i] = p
                return
        self.providers.append(p)


def config_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home())) / "freefall-win"
    else:
        base = Path.home() / ".config" / "freefall-win"
    base.mkdir(parents=True, exist_ok=True)
    return base


def config_path() -> Path:
    return config_dir() / "config.json"


def load_settings() -> Settings:
    path = config_path()
    if path.exists():
        try:
            return Settings.from_dict(json.loads(path.read_text("utf-8")))
        except Exception:
            pass
    return Settings()


def save_settings(settings: Settings) -> None:
    path = config_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings.to_dict(), indent=2), "utf-8")
    tmp.replace(path)


# ---- credential store -----------------------------------------------------

def save_key(slot: str, key: str) -> bool:
    """Store a key in the system credential store. False if unavailable."""
    if not keyring:
        return False
    try:
        keyring.set_password(KEYRING_SERVICE, slot, key)
        return True
    except Exception:
        return False


def load_key(slot: str) -> str:
    if not keyring:
        return ""
    try:
        return keyring.get_password(KEYRING_SERVICE, slot) or ""
    except Exception:
        return ""


def delete_key(slot: str) -> None:
    if not keyring:
        return
    try:
        keyring.delete_password(KEYRING_SERVICE, slot)
    except Exception:
        pass


def keyring_available() -> bool:
    return keyring is not None
