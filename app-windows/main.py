"""Freefall for Windows - entry point.

    python main.py                the tray app (Windows desktop)
    python main.py --fake         fake backends: no screen, no pointer, no mic
    python main.py --text "..."   one headless task (prints the plan), e.g.
                                    python main.py --fake --text "scroll down"
    python main.py --version

On Windows, run from a normal (non-admin) terminal. The app is DPI aware;
capture and Drive-mode coordinates are physical pixels of the primary
monitor.
"""

from __future__ import annotations

import argparse
import sys


def _win_dpi_awareness() -> None:
    """Per-monitor DPI awareness v2 so coordinates are physical pixels."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def run_gui(fake: bool = False) -> int:
    from PySide6.QtWidgets import QApplication
    from freefall_win import APP_NAME, ORG_NAME
    from freefall_win.ui.tray import FreefallApp

    _win_dpi_awareness()
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setQuitOnLastWindowClosed(False)  # lives in the tray

    try:
        controller = FreefallApp(fake=fake)
    except Exception as exc:  # no camera / display, for one
        print(f"Cannot start the desktop app: {exc}\n"
              "On a machine with no display, use --fake.",
              file=sys.stderr)
        return 1
    return app.exec()


def run_headless(text: str, mode: str, fake: bool) -> int:
    """One task, printed to stdout; exit code mirrors the repo's client."""
    from freefall_win.config import load_settings
    from freefall_win.session import TaskSession, _HeadlessUI

    settings = load_settings()
    provider = settings.active()
    if fake:
        # Fake backends mean fully offline: the scripted Demo model, never
        # a saved network endpoint.
        from freefall_win.config import Provider
        provider = Provider(name="Demo", kind="demo")
    elif provider is None:
        print("No model endpoint configured. Add one in the app, or run "
              "with --fake for the offline Demo.", file=sys.stderr)
        return 1

    if fake:
        from freefall_win.fakes import FakeCamera, FakeMic
        from freefall_win.input_backends import FakeInput
        camera, input_backend = FakeCamera(), FakeInput()
    else:
        from freefall_win.capture import open_camera
        from freefall_win.input_backends import RealInput
        from freefall_win import safety
        camera = open_camera()
        input_backend = RealInput(safety.Takeover(
            safety.StopWatch()))
    if mode not in ("dry-run", "drive", "guide"):
        print("Mode must be dry-run, drive or guide.", file=sys.stderr)
        return 2
    ui = _HeadlessUI()
    session = TaskSession(text=text, provider=provider, camera=camera,
                          input_backend=input_backend, mode=mode,
                          stop_watch=None, ui=ui)
    outcome = session.run()
    for raw, status, note in ui.steps:
        line = f"[{status}] {raw}"
        if note:
            line += f"  -  {note}"
        print(line)
    for reply in ui.replies:
        print(f"reply: {reply}")
    return 0 if outcome in ("done", "instant") else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="freefall-win",
        description="Freefall for Windows: talk, it clicks.")
    parser.add_argument("--fake", action="store_true",
                        help="fake backends: nothing captured, no input posted")
    parser.add_argument("--text", metavar="TASK",
                        help="run one task headlessly and print the plan")
    parser.add_argument("--mode", default="dry-run",
                        choices=["dry-run", "drive", "guide"],
                        help="mode for --text (default: dry-run)")
    parser.add_argument("--version", action="store_true",
                        help="print the version")
    args = parser.parse_args()

    if args.version:
        from freefall_win import __version__
        print(f"Freefall for Windows {__version__}")
        return 0
    if args.text is not None:
        if not args.text.strip():
            print("Blank --text.", file=sys.stderr)
            return 2
        return run_headless(args.text, args.mode, args.fake)
    return run_gui(fake=args.fake)


if __name__ == "__main__":
    sys.exit(main())
