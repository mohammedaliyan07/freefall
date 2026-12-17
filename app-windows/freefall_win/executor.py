"""The executor: run parsed commands, per mode, behind the safety gate.

- Dry-run: the overlay shows where the agent would act, nothing posts.
- Drive: the real mouse and keyboard, with the stop check before every
  step and takeover watched while acting.
- Guide: say/point/done only; every acting command is refused here.

Confirmations (send/delete/pay/credentials) are asked through a callback
the UI implements; a headless caller can auto-deny or auto-approve.
"""

from __future__ import annotations

import time

from . import safety
from .commands import Command


class NullOverlay:
    """An overlay that does nothing (headless runs, tests)."""

    def set_state(self, state: str, note: str = "") -> None: pass
    def show_at(self, x: int, y: int, label: str = "") -> None: pass
    def show_reply(self, text: str) -> None: pass
    def hide(self) -> None: pass


class Executor:
    def __init__(self, camera, input_backend, overlay=None, mode="dry-run",
                 stop_watch=None, ask_before_risky=True, confirmer=None,
                 on_step=None, on_reply=None) -> None:
        self.camera = camera
        self.input = input_backend
        self.overlay = overlay or NullOverlay()
        self.mode = mode
        self.stop_watch = stop_watch or safety.StopWatch()
        self.ask_before_risky = ask_before_risky
        self.confirmer = confirmer          # fn(detail) -> bool
        self.on_step = on_step              # fn(cmd, status, note)
        self.on_reply = on_reply            # fn(text)
        self.last_typed = ""
        self.last_scroll: tuple | None = None

    # ---- helpers -----------------------------------------------------------
    def _check_stop(self):
        if self.stop_watch.is_stopped():
            raise safety.Stopped(self.stop_watch.reason)

    def _note(self, cmd: Command, status: str, note: str = "") -> None:
        if self.on_step:
            self.on_step(cmd, status, note)

    def _confirm(self, detail: str) -> bool:
        if not self.ask_before_risky:
            return True
        if self.confirmer:
            return bool(self.confirmer(detail))
        return False  # no UI to ask: do not run

    def _to_screen(self, x: int, y: int) -> tuple:
        try:
            return self.camera.scale_to_screen(x, y)
        except Exception:
            return int(x), int(y)

    def _in_frame(self, x: int, y: int) -> bool:
        try:
            fw, fh = self.camera.frame_size
        except Exception:
            fw, fh = self.camera.size()
        return 0 <= x < fw and 0 <= y < fh

    # ---- execution ---------------------------------------------------------
    def execute(self, cmd: Command) -> str:
        """Run one command; returns 'done'|'skipped'|'ran'|'refused'..."""
        self._check_stop()
        self._note(cmd, "running")

        # Guide mode: refuse every acting command, point instead.
        if self.mode == safety.Mode.GUIDE and self._is_acting_in_guide(cmd):
            note = "Guide mode never acts; refused"
            self._note(cmd, "refused", note)
            return "refused"

        # Safety confirmation for what you cannot undo.
        risk = safety.assess_risk(cmd, self.last_typed)
        if risk == "confirm" and self.mode != safety.Mode.DRY_RUN:
            detail = self._risk_detail(cmd)
            if not self._confirm(detail):
                self._note(cmd, "skipped", "not confirmed")
                return "skipped"
            self._note(cmd, "confirmed")

        handler = getattr(self, f"_do_{cmd.name}", None)
        if not handler:
            self._note(cmd, "skipped", "unknown command")
            return "skipped"
        result = handler(cmd)
        if result == "ran":
            # dry-run/refused/skipped/reply handlers note their own status
            self._note(cmd, "ran")
        return result

    def _is_acting_in_guide(self, cmd: Command) -> bool:
        # release commands are cleanup and always allowed
        return cmd.name in ("move", "click", "double", "drag", "scroll",
                            "type", "press", "hold", "open")

    def _risk_detail(self, cmd: Command) -> str:
        if cmd.name == "type":
            return f"Type text that looks risky: {cmd.args.get('text', '')[:80]!r}"
        if cmd.name == "press":
            return f"Press {'+'.join(cmd.args.get('combo', []))}"
        if cmd.name == "open":
            return f"Open {cmd.args.get('target', '')!r}"
        return cmd.raw

    # ---- command handlers (name maps to the grammar) -----------------------
    def _do_move(self, cmd):
        x, y = cmd.args["x"], cmd.args["y"]
        sx, sy = self._to_screen(x, y)
        self.overlay.show_at(sx, sy)
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run", f"would move to ({sx}, {sy})")
            return "dry-run"
        self._check_stop()
        self.input.mouse_move(sx, sy)
        return "ran"

    def _do_click(self, cmd):
        x, y = cmd.args["x"], cmd.args["y"]
        if not self._in_frame(x, y):
            self._note(cmd, "refused", "coordinate outside the screenshot")
            return "refused"
        sx, sy = self._to_screen(x, y)
        self.overlay.show_at(sx, sy)
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run",
                       f"would click {cmd.args['button']} at ({sx}, {sy})")
            return "dry-run"
        self._check_stop()
        self.input.click(sx, sy, cmd.args["button"], cmd.args["times"])
        return "ran"

    def _do_double(self, cmd):
        x, y = cmd.args["x"], cmd.args["y"]
        if not self._in_frame(x, y):
            return self._refused(cmd, "coordinate outside the screenshot")
        sx, sy = self._to_screen(x, y)
        self.overlay.show_at(sx, sy)
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run", f"would double-click at ({sx}, {sy})")
            return "dry-run"
        self.input.double_click(sx, sy, cmd.args["button"])
        return "ran"

    def _do_drag(self, cmd):
        a = cmd.args
        for x, y in ((a["x1"], a["y1"]), (a["x2"], a["y2"])):
            if not self._in_frame(x, y):
                return self._refused(cmd, "coordinate outside the screenshot")
        p1 = self._to_screen(a["x1"], a["y1"])
        p2 = self._to_screen(a["x2"], a["y2"])
        self.overlay.show_at(*p1)
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run", f"would drag {p1} -> {p2}")
            return "dry-run"
        self._check_stop()
        self.input.drag(*p1, *p2)
        return "ran"

    def _do_scroll(self, cmd):
        a = cmd.args
        sx, sy = self._to_screen(a["x"], a["y"])
        self.overlay.show_at(sx, sy)
        self.last_scroll = (cmd.raw, time.time())
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run",
                       f"would scroll ({a['dx']}, {a['dy']}) at ({sx}, {sy})")
            return "dry-run"
        self._check_stop()
        self.input.scroll(sx, sy, a["dx"], a["dy"])
        return "ran"

    def _do_type(self, cmd):
        text = cmd.args["text"]
        self.last_typed = text
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run", f"would type {text[:60]!r}")
            return "dry-run"
        ok = self.input.type_text(text, stop_check=self.stop_watch.is_stopped)
        if not ok:
            raise safety.Stopped(self.stop_watch.reason)
        return "ran"

    def _do_press(self, cmd):
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run",
                       f"would press {'+'.join(cmd.args['combo'])}")
            return "dry-run"
        self._check_stop()
        self.input.press(cmd.args["combo"])
        return "ran"

    def _do_hold(self, cmd):
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run", "would hold")
            return "dry-run"
        if "mouse_button" in cmd.args:
            self.input.hold_mouse(cmd.args["mouse_button"])
        else:
            self.input.hold_key(cmd.args["key"])
        return "ran"

    def _do_release(self, cmd):
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run", "would release")
            return "dry-run"
        if "mouse_button" in cmd.args:
            self.input.release_mouse(cmd.args["mouse_button"])
        else:
            self.input.release_key(cmd.args["key"])
        return "ran"

    def _do_wait(self, cmd):
        # Checks for stop wake up early instead of sleeping the whole time.
        self.stop_watch.wait(cmd.args["ms"] / 1000.0)
        self._check_stop()
        return "ran"

    def _do_say(self, cmd):
        self.overlay.show_reply(cmd.args["text"])
        if self.on_reply:
            self.on_reply(cmd.args["text"])
        self._note(cmd, "reply", cmd.args["text"])
        return "reply"

    def _do_done(self, cmd):
        return "done"

    def _do_open(self, cmd):
        target = cmd.args["target"]
        if self.mode == safety.Mode.DRY_RUN:
            self._note(cmd, "dry-run", f"would open {target!r}")
            return "dry-run"
        if not self.input.open_target(target):
            self._note(cmd, "skipped", f"could not open {target!r}")
            return "skipped"
        return "ran"

    def _do_point(self, cmd):
        x, y = cmd.args["x"], cmd.args["y"]
        sx, sy = self._to_screen(x, y)
        self.overlay.show_at(sx, sy, cmd.args.get("label", ""))
        return "ran"

    def _refused(self, cmd, why):
        self._note(cmd, "refused", why)
        return "refused"

    def release_all(self):
        try:
            self.input.release_all()
        except Exception:
            pass
