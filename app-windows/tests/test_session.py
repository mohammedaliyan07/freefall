"""End-to-end session tests on fake backends: offline, no network, no input.

The Demo model plans; the FakeInput records; the executor's safety rules
decide what runs. This is the same loop the GUI runs.
"""

from freefall_win.config import Provider
from freefall_win.fakes import FakeCamera, FakeMic
from freefall_win.input_backends import FakeInput
from freefall_win.session import TaskSession, _HeadlessUI


def make_session(text, mode="dry-run", ui=None, stop_watch=None,
                 ask_before_risky=True):
    demo = Provider(name="Demo", kind="demo")
    camera = FakeCamera()
    inp = FakeInput()
    ui = ui or _HeadlessUI()
    s = TaskSession(text=text, provider=demo, camera=camera,
                    input_backend=inp, mode=mode, stop_watch=stop_watch,
                    ui=ui, ask_before_risky=ask_before_risky)
    return s, inp


def test_dry_run_posts_nothing():
    s, inp = make_session("open notepad and type hello")
    assert s.run() == "done"
    assert inp.log == []  # nothing posted in dry-run
    dry_notes = [n for (_r, st, n) in s.ui.steps if st == "dry-run"]
    assert any("would click" in n for n in dry_notes)
    assert any("would type" in n for n in dry_notes)


def test_drive_mode_executes():
    s, inp = make_session("open notepad and type hello", mode="drive")
    assert s.run() == "done"
    kinds = [name for (name, _kw) in inp.log]
    assert "click" in kinds and "type" in kinds


def test_guide_mode_refuses_acting():
    s, inp = make_session("find the field", mode="guide")
    assert s.run() == "done"
    assert inp.log == []
    refused = [st for (_r, st, _n) in s.ui.steps if st == "refused"]
    assert refused  # click/type refused in Guide


def test_instant_command_no_model():
    s, inp = make_session("scroll down")
    assert s.run() == "instant"
    # dry-run default: shows the plan, posts nothing.
    assert inp.log == []
    dry_notes = [n for (_r, st, n) in s.ui.steps if st == "dry-run"]
    assert any("would scroll" in n for n in dry_notes)


def test_instant_in_drive():
    s, inp = make_session("next tab", mode="drive")
    assert s.run() == "instant"
    assert inp.log[0] == ("press", {"combo": ["ctrl", "tab"]})


def test_stop_request_phrase():
    s, inp = make_session("never mind", mode="drive")
    assert s.run() == "stopped"


def test_esc_twice_stops_session():
    from freefall_win import safety
    import threading
    import time
    sw = safety.StopWatch()
    s, inp = make_session("open notepad and type hello", mode="drive",
                           stop_watch=sw)
    outcome = {}

    def runner():
        outcome["value"] = s.run()

    t = threading.Thread(target=runner)
    t.start()
    # Stop after the first step has actually happened.
    deadline = time.time() + 5
    while not s.ui.steps and time.time() < deadline:
        time.sleep(0.01)
    sw.stop("Esc pressed twice")
    t.join(5)
    assert outcome.get("value") == "stopped"


def test_takeover_stops_session():
    from freefall_win import safety
    import threading
    import time
    sw = safety.StopWatch()
    tk = safety.Takeover(sw)
    s, inp = make_session("open notepad and type hello", mode="drive",
                          stop_watch=sw)
    outcome = {}

    def runner():
        outcome["value"] = s.run()

    t = threading.Thread(target=runner)
    t.start()
    deadline = time.time() + 5
    while not s.ui.steps and time.time() < deadline:
        time.sleep(0.01)
    tk.user_event("mouse")
    t.join(5)
    assert outcome.get("value") == "stopped"


def test_confirmation_gate():
    from freefall_win.commands import parse_line
    from freefall_win import safety
    from freefall_win.executor import Executor
    cam, inp = FakeCamera(), FakeInput()
    sw = safety.StopWatch()
    ui = _HeadlessUI(confirm=False)  # the user refuses
    ex = Executor(cam, inp, mode="drive", stop_watch=sw,
                  ask_before_risky=True,
                  confirmer=lambda d: ui.on_confirm(d),
                  on_step=lambda c, st, n: None)
    ex.execute(parse_line('type "send the email"'))
    assert inp.log == []  # not confirmed: nothing typed
    ui2 = _HeadlessUI(confirm=True)  # the user approves
    ex2 = Executor(cam, inp, mode="drive", stop_watch=sw,
                   ask_before_risky=True,
                   confirmer=lambda d: ui2.on_confirm(d))
    ex2.execute(parse_line('type "send the email"'))
    assert inp.log and inp.log[0][0] == "type"


def test_say_and_done_reach_the_ui():
    s, inp = make_session("open notepad and type hello", mode="drive")
    s.run()
    assert any("Demo" in r for r in s.ui.replies)


def test_planner_prompt_mentions_mode_and_size():
    from freefall_win.planner import build_system_prompt
    p = build_system_prompt("guide", 800, 600)
    assert "Guide mode" in p and "800x600" in p
    p2 = build_system_prompt("dry-run", 1920, 1080)
    assert "1920x1080" in p2


def test_invalid_lines_are_skipped_not_run():
    from freefall_win.commands import parse_reply
    cmds = list(parse_reply(
        "frobnicate 1 2\nclick 1 2\ntype \"hi\"\n"))
    assert cmds[0][0] is None
    assert cmds[1][0].name == "click"
    assert cmds[2][0].args["text"] == "hi"


def test_fake_mic_roundtrip():
    mic = FakeMic()
    assert mic.available() and mic.start()
    wav = mic.stop()
    assert wav[:4] == b"RIFF"  # a real WAV container
