from freefall_win.commands import parse_line
from freefall_win import safety


def test_modes_default_dry_run():
    assert safety.Mode.default() == safety.Mode.DRY_RUN


def test_risky_typed_text():
    assert safety.assess_risk(parse_line('type "send the message now"')) \
        == "confirm"
    assert safety.assess_risk(parse_line('type "delete all files"')) \
        == "confirm"
    assert safety.assess_risk(parse_line('type "my password is hunter2"')) \
        == "confirm"
    assert safety.assess_risk(parse_line('type "hello world"')) == "none"


def test_risky_enter_after_risky_typing():
    press = parse_line("press enter")
    assert safety.assess_risk(press, last_typed="buy the ticket please") \
        == "confirm"
    assert safety.assess_risk(press, last_typed="nice weather") == "none"


def test_risky_shift_delete():
    assert safety.assess_risk(parse_line("press shift+delete")) == "confirm"
    assert safety.assess_risk(parse_line("press delete")) == "none"
    assert safety.assess_risk(parse_line("press ctrl+a")) == "none"


def test_risky_open_payment_url():
    assert safety.assess_risk(
        parse_line('open "https://shop.example/checkout"')) == "confirm"
    assert safety.assess_risk(
        parse_line('open "https://example.com/about"')) == "none"


def test_stop_watch_reason():
    sw = safety.StopWatch()
    assert not sw.is_stopped()
    sw.stop("Esc pressed twice")
    assert sw.is_stopped() and sw.reason == "Esc pressed twice"


def test_esc_twice_window():
    import time
    now = time.monotonic()
    assert safety.count_esc_twice([now - 2.0, now - 1.0, now])
    assert not safety.count_esc_twice([now - 2.0, now])
    assert not safety.count_esc_twice([now])


def test_takeover_filters_own_posts():
    sw = safety.StopWatch()
    tk = safety.Takeover(sw)
    tk.note_own_post()
    tk.user_event("mouse")  # correlated with our own post: not a takeover
    assert not sw.is_stopped()
    tk.own_posts = [0.0]  # long ago
    tk.user_event("mouse")
    assert sw.is_stopped() and "user input" in sw.reason
