"""GUI smoke test - offscreen, no display needed.

    QT_QPA_PLATFORM=offscreen python tests/gui_smoke.py

Builds the whole app with fake backends, seeds onboarded settings with the
Demo provider, drives one instant task and one Demo task through the
controller, pokes the overlay, and exits 0 when every widget behaved.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="ffw-gui-")
    home = os.path.join(tmp, "home")
    os.makedirs(home, exist_ok=True)
    os.environ["HOME"] = home           # POSIX: Path.home() follows HOME
    os.environ["USERPROFILE"] = home    # Windows equivalent
    cfg_dir = os.path.join(home, ".config", "freefall-win")
    os.makedirs(cfg_dir, exist_ok=True)
    with open(os.path.join(cfg_dir, "config.json"), "w", encoding="utf-8") as f:
        json.dump({
            "mode": "dry-run", "onboarded": True,
            "providers": [{"id": "seeddemo", "name": "Demo", "kind": "demo"}],
            "active_provider": "seeddemo", "stt": {"enabled": False},
        }, f)

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from freefall_win.ui.tray import FreefallApp

    app = QApplication(sys.argv[:1])
    controller = FreefallApp(fake=True)

    # The overlay accepts positions and states.
    controller.overlay.show_at(120, 90, "the search field")
    controller.overlay.set_state("listening", "listening...")
    controller.overlay.set_state("working")

    # The popover shows and reflects the provider.
    controller.popover.set_provider_label("Demo (offline)")
    assert controller.popover.isVisible() is False
    controller.popover.show()
    assert controller.popover.isVisible()

    # An instant task runs through the controller end to end.
    controller.ask("next tab")
    deadline = time.time() + 10
    seen = False
    while time.time() < deadline:
        app.processEvents()
        if "instant" in controller.popover.status_label.text():
            seen = True
            break
        time.sleep(0.02)
    assert seen, "instant task did not reach the popover status"

    # A Demo-model task runs too (dry-run notes in the steps list).
    controller.popover.clear_task()
    controller.ask("open the settings app")
    deadline = time.time() + 15
    seen = False
    while time.time() < deadline:
        app.processEvents()
        if controller.popover.steps.count() > 0:
            seen = True
            break
        time.sleep(0.02)
    assert seen, "demo task produced no steps"

    # Let the repaints happen, then close down.
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)
    controller.quit()
    for _ in range(10):
        app.processEvents()
    print("gui smoke OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
