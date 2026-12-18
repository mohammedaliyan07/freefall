"""The task session: one request from start to done.

Flow: request text -> instant commands run without any model call; anything
else goes to the planner. The planner loop captures a fresh frame each turn,
streams command lines and executes each complete line as it arrives, until
the model writes `done`, the turn limit is reached, or something stops
the run (Esc twice, your input taking over, a provider error).

The session is Qt-free: the UI (or a test) implements the callbacks. It is
meant to run on a worker thread; all callbacks arrive on that thread, so
the UI bridges them onto its own thread.
"""

from __future__ import annotations

from . import commands as C
from . import instant, safety
from .executor import Executor
from .planner import Planner

MAX_TURNS = 8
STEP_LIMIT = 40  # safety net: refuse to act forever


class SessionUI:
    """What the session tells the outside world. Subclass or duck-type."""

    def on_state(self, state: str, note: str = "") -> None: ...          # idle|listening|thinking|working|paused|done|error
    def on_step(self, cmd, status: str, note: str = "") -> None: ...      # a command's progress
    def on_reply(self, text: str) -> None: ...                            # say/done text for the user
    def on_confirm(self, detail: str) -> bool: ...                        # confirmation, False = do not run
    def on_finish(self, summary: str, outcome: str) -> None: ...          # outcome: done|stopped|error|instant


class _HeadlessUI(SessionUI):
    """A no-op UI: headless runs and tests."""

    def __init__(self, confirm=True):
        self.confirm_answer = confirm
        self.states: list = []
        self.steps: list = []
        self.replies: list = []

    def on_state(self, state, note=""):
        self.states.append((state, note))

    def on_step(self, cmd, status, note=""):
        self.steps.append((cmd.raw if cmd else "?", status, note))

    def on_reply(self, text):
        self.replies.append(text)

    def on_confirm(self, detail):
        return self.confirm_answer

    def on_finish(self, summary, outcome):
        pass


class TaskSession:
    """One request, run to completion."""

    def __init__(self, text: str, provider, camera, input_backend, overlay=None,
                 mode="dry-run", stop_watch=None, ui: SessionUI | None = None,
                 ask_before_risky=True) -> None:
        self.text = (text or "").strip()
        self.provider = provider
        self.camera = camera
        self.ui = ui or _HeadlessUI()
        self.stop_watch = stop_watch or safety.StopWatch()
        self.mode = mode
        executor_overlay = overlay
        self.executor = Executor(
            camera=camera,
            input_backend=input_backend,
            overlay=executor_overlay,
            mode=mode,
            stop_watch=self.stop_watch,
            ask_before_risky=ask_before_risky,
            confirmer=lambda detail: self.ui.on_confirm(detail),
            on_step=lambda cmd, status, note: self.ui.on_step(cmd, status, note),
            on_reply=lambda text: self.ui.on_reply(text),
        )
        screen = camera.size()
        self.planner = Planner(provider, screen_size=screen)

    # ---- run ----------------------------------------------------------------
    def run(self) -> str:
        """Run the task; returns the outcome: done|stopped|error|instant."""
        if not self.text:
            self.ui.on_finish("nothing asked", "error")
            return "error"
        try:
            outcome = self._run_inner()
        except safety.Stopped as exc:
            self.executor.release_all()
            self.ui.on_state("paused", str(exc))
            self.ui.on_finish(str(exc), "stopped")
            return "stopped"
        except Exception as exc:  # provider errors, capture errors
            self.executor.release_all()
            self.ui.on_state("error", str(exc))
            self.ui.on_finish(f"error: {exc}", "error")
            return "error"
        return outcome

    def _run_inner(self) -> str:
        # 1) instant commands: no model, no key, no network.
        sentinel, cmds = instant.parse_for_instant(
            self.text, *self.camera.size())
        if sentinel is instant.STOP:
            self.stop_watch.stop("stop requested")
            self.ui.on_finish("stopped by request", "stopped")
            return "stopped"
        if cmds:
            self.ui.on_state("working", "instant command")
            for cmd in cmds:
                if self.stop_watch.is_stopped():
                    return self._finish_stopped()
                self.executor.execute(cmd)
            self.ui.on_state("done")
            self.ui.on_finish("instant command done", "instant")
            return "instant"

        # 2) planner loop with fresh frames.
        self.planner.start(self.mode)
        turn = 0
        steps = 0
        while not self.stop_watch.is_stopped():
            turn += 1
            if turn > MAX_TURNS:
                self.ui.on_reply("Turn limit reached; stopping here.")
                break
            self.ui.on_state("thinking", f"turn {turn}")
            jpeg, fw, fh, ts = self.camera.frame()
            follow_up = "What is left to do? Continue or finish with done."
            user_text = self.text if turn == 1 else follow_up
            self.ui.on_state("working", f"turn {turn}")
            got_command = False
            done_summary = ""
            try:
                for cmd, line in self._stream(jpeg, user_text):
                    if self.stop_watch.is_stopped():
                        break
                    if cmd is None:
                        self.ui.on_step(None, "invalid", line)
                        continue
                    got_command = True
                    if cmd.name == "done":
                        done_summary = cmd.args.get("summary", "")
                        break
                    steps += 1
                    if steps > STEP_LIMIT:
                        self.stop_watch.stop("step limit reached")
                        break
                    self.executor.execute(cmd)
            except safety.Stopped:
                raise
            if done_summary or self.stop_watch.is_stopped():
                if done_summary:
                    self.ui.on_reply(done_summary)
                break
            if not got_command:
                # The model answered with nothing usable; do not spin.
                self.ui.on_reply("The model returned no commands; stopping.")
                break
        if self.stop_watch.is_stopped() and not done_summary:
            raise safety.Stopped(self.stop_watch.reason)
        self.executor.release_all()
        self.ui.on_state("done")
        self.ui.on_finish(done_summary or "task finished", "done")
        return "done"

    def _finish_stopped(self) -> str:
        self.executor.release_all()
        self.ui.on_state("paused", self.stop_watch.reason)
        self.ui.on_finish(self.stop_watch.reason, "stopped")
        return "stopped"

    def _stream(self, jpeg: bytes, user_text: str):
        """Stream lines from the planner, yielding parsed commands."""
        for line in self.planner.stream(user_text, jpeg):
            try:
                yield C.parse_line(line), line
            except C.CommandError as exc:
                yield None, f"{line}  (skipped: {exc})"

    def stop(self, reason: str = "stopped") -> None:
        self.stop_watch.stop(reason)
