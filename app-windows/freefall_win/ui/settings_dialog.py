"""Settings: manage your custom endpoints, voice, safety and shortcuts.

Providers are a list: add one per endpoint you use (different vendors,
local servers, gateways) and switch the active one from Settings. Each
provider stores its kind, base URL, model and key (in the system
credential store when available, in memory otherwise).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox,
                               QComboBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QPushButton,
                               QTabWidget, QVBoxLayout, QWidget)

from .. import __version__
from ..config import (PRESET_BASE_URLS, Provider, Settings,
                      delete_key, keyring_available, save_key)

KIND_LABELS = {
    "openai-compatible": "OpenAI-compatible (/v1/chat/completions)",
    "anthropic": "Anthropic-compatible (/v1/messages)",
    "demo": "Demo (offline, no key)",
}


class ProviderEditor(QDialog):
    def __init__(self, parent, provider: Provider | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Model endpoint")
        self.setMinimumWidth(460)
        self._orig_id = provider.id if provider else ""
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit(provider.name if provider else "Custom API")
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(list(KIND_LABELS.values()))
        if provider:
            self.kind_combo.setCurrentText(KIND_LABELS.get(provider.kind,
                                            KIND_LABELS["openai-compatible"]))
        self.base_edit = QLineEdit(provider.base_url if provider else "")
        self.base_edit.setPlaceholderText("https://your-endpoint.example/v1")
        self.model_edit = QLineEdit(provider.model if provider else "")
        self.model_edit.setPlaceholderText("your model name")
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("paste a new key to replace (credential store)")
        form.addRow("Name", self.name_edit)
        form.addRow("Kind", self.kind_combo)
        form.addRow("Base URL", self.base_edit)
        form.addRow("Model", self.model_edit)
        form.addRow("API key", self.key_edit)
        lay.addLayout(form)
        presets = QHBoxLayout()
        hint = QLabel("Presets fill the base URL only: ")
        presets.addWidget(hint)
        for name, url in PRESET_BASE_URLS.items():
            btn = QPushButton(name)
            btn.clicked.connect(lambda _c, u=url: self.base_edit.setText(u))
            presets.addWidget(btn)
        lay.addLayout(presets)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        self._kind_changed()

    def _kind_changed(self) -> None:
        demo = self.kind_combo.currentText().startswith("Demo")
        for w in (self.base_edit, self.model_edit, self.key_edit):
            w.setEnabled(not demo)

    def _accept(self) -> None:
        label = self.kind_combo.currentText()
        kind = next((k for k, v in KIND_LABELS.items() if v == label),
                    "openai-compatible")
        if kind != "demo" and (not self.base_edit.text().strip()
                                or not self.model_edit.text().strip()):
            self.base_edit.setFocus()
            return
        self.provider = Provider(
            id=self._orig_id or None,
            name=self.name_edit.text().strip() or "Custom API",
            kind=kind,
            base_url=self.base_edit.text().strip(),
            model=self.model_edit.text().strip())
        self.accept()

    def new_key(self) -> str:
        return self.key_edit.text().strip()


class SettingsDialog(QDialog):
    applied = Signal(object)

    def __init__(self, parent, settings: Settings) -> None:
        super().__init__(parent)
        self.setWindowTitle("Freefall settings")
        self.setMinimumSize(540, 480)
        self._settings = settings
        tabs = QTabWidget()
        tabs.addTab(self._models_tab(), "Models")
        tabs.addTab(self._voice_tab(), "Voice")
        tabs.addTab(self._safety_tab(), "Safety & keys")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel
                                  | QDialogButtonBox.Apply)
        buttons.button(QDialogButtonBox.Ok).clicked.connect(self._ok)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self._apply)
        buttons.button(QDialogButtonBox.Cancel).clicked.connect(self.reject)
        root = QVBoxLayout(self)
        root.addWidget(tabs)
        root.addWidget(buttons)

    # ---- tabs ---------------------------------------------------------------
    def _models_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        self.provider_list = QListWidget()
        self.provider_list.setMinimumWidth(240)
        for p in self._settings.providers:
            self.provider_list.addItem(f"{p.name} - {p.describe()}")
        right = QVBoxLayout()
        self.active_label = QLabel("Active provider: -")
        right.addWidget(self.active_label)
        btn_use = QPushButton("Use selected")
        btn_use.clicked.connect(self._use_active)
        btn_add = QPushButton("Add endpoint...")
        btn_add.clicked.connect(self._add_provider)
        btn_edit = QPushButton("Edit selected...")
        btn_edit.clicked.connect(self._edit_provider)
        btn_remove = QPushButton("Remove selected")
        btn_remove.clicked.connect(self._remove_provider)
        for b in (btn_use, btn_add, btn_edit, btn_remove):
            right.addWidget(b)
        stretch = QLabel("Add one endpoint per API you use. The active one "
                         "receives your screen frames and requests while a "
                         "task runs.")
        stretch.setWordWrap(True)
        right.addWidget(stretch)
        right.addStretch(1)
        lay.addWidget(self.provider_list)
        lay.addLayout(right, 1)
        self._refresh_models()
        return w

    def _voice_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        stt = self._settings.stt
        self.stt_enabled = QCheckBox("Voice enabled (OpenAI-compatible "
                                     "/audio/transcriptions endpoint)")
        self.stt_enabled.setChecked(stt.enabled)
        self.stt_base = QLineEdit(stt.base_url)
        self.stt_base.setPlaceholderText("https://your-endpoint.example/v1")
        self.stt_model = QLineEdit(stt.model)
        self.stt_model.setPlaceholderText("whisper-1, gpt-4o-mini-transcribe, ...")
        self.stt_lang = QLineEdit(stt.language)
        self.stt_lang.setPlaceholderText("en, fr, hi, ... (optional)")
        self.stt_key = QLineEdit()
        self.stt_key.setEchoMode(QLineEdit.Password)
        self.stt_key.setPlaceholderText("paste a new key to replace")
        self.speak_replies = QCheckBox("Speak replies (system voice; off = "
                                        "written only, like the macOS app)")
        self.speak_replies.setChecked(self._settings.speak_replies)
        form.addRow(self.stt_enabled)
        form.addRow("Base URL", self.stt_base)
        form.addRow("Model", self.stt_model)
        form.addRow("Language", self.stt_lang)
        form.addRow("API key", self.stt_key)
        form.addRow(self.speak_replies)
        return w

    def _safety_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.allow_drive = QCheckBox("Allow Drive mode (real mouse and "
                                     "keyboard; opt-in)")
        self.allow_drive.setChecked(self._settings.allow_drive)
        self.ask_risky = QCheckBox("Ask before what cannot be undone "
                                   "(send, delete, pay, credentials)")
        self.ask_risky.setChecked(self._settings.ask_before_risky)
        self.hotkey_edit = QLineEdit(self._settings.talk_hotkey)
        self.hotkey_edit.setPlaceholderText("ctrl+space")
        form.addRow(self.allow_drive)
        form.addRow(self.ask_risky)
        form.addRow("Talk shortcut", self.hotkey_edit)
        note = QLabel(f"Freefall for Windows {__version__}. Esc twice stops "
                      "everything in every mode. Your input always wins.")
        note.setWordWrap(True)
        form.addRow(note)
        return w

    # ---- providers list ------------------------------------------------------
    def _refresh_models(self) -> None:
        self.provider_list.clear()
        for p in self._settings.providers:
            mark = "* " if p.id == self._settings.active_provider else ""
            self.provider_list.addItem(f"{mark}{p.name} - {p.describe()}")
        active = self._settings.active()
        self.active_label.setText(
            f"Active provider: {active.describe() if active else '(none)'}"
            if active else "Active provider: (none - run onboarding)")

    def _selected_provider(self) -> Provider | None:
        row = self.provider_list.currentRow()
        if 0 <= row < len(self._settings.providers):
            return self._settings.providers[row]
        return None

    def _use_active(self) -> None:
        p = self._selected_provider()
        if p:
            self._settings.active_provider = p.id
            self._refresh_models()

    def _add_provider(self) -> None:
        dlg = ProviderEditor(self)
        if dlg.exec() == QDialog.Accepted:
            p = dlg.provider
            if dlg.new_key() and keyring_available():
                save_key(p.id, dlg.new_key())
            self._settings.providers.append(p)
            self._refresh_models()

    def _edit_provider(self) -> None:
        p = self._selected_provider()
        if not p:
            return
        dlg = ProviderEditor(self, p)
        if dlg.exec() == QDialog.Accepted:
            new = dlg.provider
            new.id = p.id
            if dlg.new_key():
                if keyring_available():
                    save_key(new.id, dlg.new_key())
                else:
                    new.key = dlg.new_key()
            else:
                new.key = p.key  # keep the in-memory copy
            idx = self._settings.providers.index(p)
            self._settings.providers[idx] = new
            self._refresh_models()

    def _remove_provider(self) -> None:
        p = self._selected_provider()
        if not p:
            return
        self._settings.providers.remove(p)
        delete_key(p.id)
        if self._settings.active_provider == p.id:
            self._settings.active_provider = (
                self._settings.providers[0].id
                if self._settings.providers else "")
        self._refresh_models()

    # ---- apply ---------------------------------------------------------------
    def _apply(self) -> None:
        s = self._settings
        s.speak_replies = self.speak_replies.isChecked()
        s.allow_drive = self.allow_drive.isChecked()
        s.ask_before_risky = self.ask_risky.isChecked()
        s.talk_hotkey = self.hotkey_edit.text().strip() or "ctrl+space"
        s.stt.enabled = self.stt_enabled.isChecked()
        s.stt.base_url = self.stt_base.text().strip()
        s.stt.model = self.stt_model.text().strip()
        s.stt.language = self.stt_lang.text().strip()
        if self.stt_key.text().strip():
            if keyring_available():
                save_key("stt", self.stt_key.text().strip())
            else:
                s.stt.key = self.stt_key.text().strip()
        self.applied.emit(s)

    def _ok(self) -> None:
        self._apply()
        self.accept()
