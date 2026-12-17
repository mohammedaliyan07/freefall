"""Onboarding: what leaves your computer, your custom endpoint, your voice.

The first run explains plainly that screen frames and the text of what
you ask go to the endpoint you configure (nothing leaves with the Demo
model), then sets up:

- the planner provider: fully custom - kind, base URL, model name, key.
  Presets only pre-fill a base URL; there is no default model. A
  keyless offline Demo is one click away.
- speech to text: none (type), or your own OpenAI-compatible
  /audio/transcriptions endpoint.

Keys go to the system credential store, never to the config file.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout,
                                QHBoxLayout, QLabel, QLineEdit, QRadioButton,
                                QVBoxLayout, QWizard, QWizardPage)

from ..config import (PRESET_BASE_URLS, Provider, Settings, SttConfig,
                      keyring_available, save_key)


class WelcomePage(QWizardPage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Talk, it clicks - on Windows")
        self.setSubTitle("Freefall is a voice and screen agent for your desktop.")
        lay = QVBoxLayout(self)
        body = QLabel(
            "You ask, out loud or by typing. Freefall captures your screen, "
            "sends the frame with your request to the model endpoint you "
            "configure, and executes the commands the model writes - click, "
            "type, press, scroll - through a safety gate.\n\n"
            "What leaves your computer: your screen frames and the text you "
            "ask, sent to the endpoint you pick while a task runs. Your key "
            "is stored in the system credential store, never in a file. "
            "Nothing is sent anywhere with the offline Demo model. "
            "No telemetry.")
        body.setWordWrap(True)
        lay.addWidget(body)
        self._agree = QCheckBox(
            "I understand what leaves my computer to the endpoint I pick.")
        self.registerField("agree*", self._agree)
        lay.addWidget(self._agree)


class ProviderPage(QWizardPage):
    """Pick a kind of endpoint and fill it in. Custom is the default."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Your model endpoint")
        self.setSubTitle("Bring your own API - any OpenAI-compatible or "
                         "Anthropic-compatible server. No default model.")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.kind_combo = QComboBox()
        self.kind_combo.addItems([
            "Custom - OpenAI-compatible (/v1/chat/completions)",
            "Custom - Anthropic-compatible (/v1/messages)",
            "OpenRouter (OpenAI-compatible)",
            "OpenAI (OpenAI-compatible)",
            "Anthropic",
            "Ollama (local, OpenAI-compatible)",
            "LM Studio (local, OpenAI-compatible)",
            "Demo - offline, no key, no network",
        ])
        self.kind_combo.currentIndexChanged.connect(self._preset_changed)
        self.base_edit = QLineEdit()
        self.base_edit.setPlaceholderText("https://your-endpoint.example/v1")
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("your model name")
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("key (stored in the credential store)")
        form.addRow("Endpoint type", self.kind_combo)
        form.addRow("Base URL", self.base_edit)
        form.addRow("Model", self.model_edit)
        form.addRow("API key", self.key_edit)
        lay.addLayout(form)
        hint = QLabel("Windows key combos are planned as ctrl+...; your key "
                      "never appears in logs or files.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.registerField("provider_kind", self.kind_combo)
        self.registerField("provider_base*", self.base_edit)
        self.registerField("provider_model*", self.model_edit)
        self.registerField("provider_key", self.key_edit)

    def initializePage(self) -> None:
        # Demo needs neither base URL nor model; validate accordingly.
        pass

    def _preset_changed(self, index: int) -> None:
        label = self.kind_combo.currentText()
        if label.startswith("Demo"):
            self.base_edit.clear()
            self.model_edit.clear()
            self.base_edit.setEnabled(False)
            self.model_edit.setEnabled(False)
            self.key_edit.setEnabled(False)
            return
        self.base_edit.setEnabled(True)
        self.model_edit.setEnabled(True)
        self.key_edit.setEnabled(True)
        for preset, url in PRESET_BASE_URLS.items():
            if label.startswith(preset.split(" (")[0]):
                self.base_edit.setText(url)
                return
        # Custom: leave everything empty on purpose.

    def isComplete(self) -> bool:
        if self.kind_combo.currentText().startswith("Demo"):
            return True
        return bool(self.base_edit.text().strip()) and bool(
            self.model_edit.text().strip())

    def provider(self) -> Provider:
        label = self.kind_combo.currentText()
        if label.startswith("Demo"):
            return Provider(name="Demo", kind="demo")
        if label.startswith("Custom - Anthropic"):
            kind = "anthropic"
        else:
            kind = "openai-compatible"
        if label.startswith("OpenRouter"):
            name = "OpenRouter"
        elif label.startswith("OpenAI"):
            name = "OpenAI"
        elif label.startswith("Anthropic"):
            name = "Anthropic"
        elif label.startswith("Ollama"):
            name = "Ollama"
        elif label.startswith("LM Studio"):
            name = "LM Studio"
        else:
            name = "Custom API"
        return Provider(
            name=name, kind=kind,
            base_url=self.base_edit.text().strip(),
            model=self.model_edit.text().strip(),
            key=self.key_edit.text().strip() or "")


class SpeechPage(QWizardPage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Push to talk")
        self.setSubTitle("Hold Ctrl+Space and speak; the audio goes to your "
                         "speech-to-text endpoint. Or just type.")
        lay = QVBoxLayout(self)
        self.radio_off = QRadioButton("No voice - I will type requests")
        self.radio_on = QRadioButton("Voice via my own endpoint "
                                     "(OpenAI-compatible /audio/transcriptions)")
        self.radio_off.setChecked(True)
        lay.addWidget(self.radio_off)
        lay.addWidget(self.radio_on)
        form = QFormLayout()
        self.base_edit = QLineEdit()
        self.base_edit.setPlaceholderText("https://your-endpoint.example/v1")
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("e.g. whisper-1 or gpt-4o-mini-transcribe")
        self.lang_edit = QLineEdit()
        self.lang_edit.setPlaceholderText("language code, e.g. en, fr, hi (optional)")
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        form.addRow("Base URL", self.base_edit)
        form.addRow("Model", self.model_edit)
        form.addRow("Language", self.lang_edit)
        form.addRow("API key", self.key_edit)
        lay.addLayout(form)
        self.radio_on.toggled.connect(self._toggled)
        self._toggled(False)

    def _toggled(self, on: bool) -> None:
        for w in (self.base_edit, self.model_edit, self.lang_edit, self.key_edit):
            w.setEnabled(on)

    def stt(self) -> SttConfig:
        return SttConfig(
            enabled=self.radio_on.isChecked(),
            base_url=self.base_edit.text().strip(),
            model=self.model_edit.text().strip(),
            language=self.lang_edit.text().strip(),
            key=self.key_edit.text().strip() or "",
        )


class ReadyPage(QWizardPage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTitle("Ready")
        self.setSubTitle("Try it with a dry run first")
        lay = QVBoxLayout(self)
        body = QLabel(
            "Hold Ctrl+Space from any app and speak, or type in the popover.\n\n"
            "Try now: type \"scroll down\" or \"next tab\" - instant commands "
            "that need no model at all. Or ask for anything and watch the plan "
            "on the overlay: Dry-run shows where it would act and clicks "
            "nothing, Drive (after its opt-in in Settings) uses the real mouse "
            "and keyboard, Guide explains and points.\n\n"
            "Esc twice stops everything, in every mode. Your input wins: "
            "touching the mouse or keyboard during Drive stops the agent.")
        body.setWordWrap(True)
        lay.addWidget(body)
        self._demo_hint = QLabel("")
        lay.addWidget(self._demo_hint)

    def set_demo_hint(self, text: str) -> None:
        self._demo_hint.setText(text)


def build_settings(wizard: QWizard) -> Settings:
    """Read the wizard into a Settings object (no saving here)."""
    s = Settings()
    provider_page = wizard.page(1)
    stt_page = wizard.page(2)
    provider = provider_page.provider()
    s.providers = [provider]
    s.active_provider = provider.id
    s.stt = stt_page.stt()
    s.onboarded = True
    return s


def run_onboarding(parent, existing: Settings | None = None) -> Settings | None:
    """Show the wizard; returns new settings (unsaved) or None on cancel."""
    wizard = QWizard(parent)
    wizard.setWindowTitle("Set up Freefall")
    wizard.setWizardStyle(QWizard.ModernStyle)
    wizard.setMinimumSize(560, 480)
    welcome = WelcomePage()
    provider = ProviderPage()
    speech = SpeechPage()
    ready = ReadyPage()
    wizard.addPage(welcome)
    wizard.addPage(provider)
    wizard.addPage(speech)
    wizard.addPage(ready)
    if existing and existing.providers:
        p = existing.active() or existing.providers[0]
        idx = 0
        if p.kind == "anthropic":
            idx = 1 if p.name.startswith("Custom") else 4
        elif p.kind == "demo":
            idx = 7
        else:
            if p.name == "OpenRouter":
                idx = 2
            elif p.name == "OpenAI":
                idx = 3
            elif p.name == "Ollama":
                idx = 5
            elif p.name == "LM Studio":
                idx = 6
        provider.kind_combo.setCurrentIndex(idx)
        if p.kind != "demo":
            provider.base_edit.setText(p.base_url)
            provider.model_edit.setText(p.model)
    if existing and existing.stt.enabled:
        speech.radio_on.setChecked(True)
        speech.base_edit.setText(existing.stt.base_url)
        speech.model_edit.setText(existing.stt.model)
        speech.lang_edit.setText(existing.stt.language)
    if wizard.exec() != QWizard.Accepted:
        return None
    settings = build_settings(wizard)
    # Persist keys: credential store if available; memory only otherwise.
    p = settings.providers[0]
    if p.kind != "demo" and p.key:
        if keyring_available():
            save_key(p.id, p.key)
            p.key = ""  # stored; memory copy cleared on save
    if settings.stt.enabled and settings.stt.key:
        if keyring_available():
            save_key("stt", settings.stt.key)
            settings.stt.key = ""
    return settings
