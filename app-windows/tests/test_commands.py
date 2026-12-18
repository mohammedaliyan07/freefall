from freefall_win.commands import CommandError, parse_line


def ok(line):
    return parse_line(line)


def test_click_forms():
    c = ok('click 100 200')
    assert (c.name, c.args["x"], c.args["y"], c.args["button"]) == (
        "click", 100, 200, "left")
    c = ok('click 10 20 right')
    assert c.args["button"] == "right"
    c = ok('click 10 20 middle x3')
    assert c.args["button"] == "middle" and c.args["times"] == 3
    c = ok('double 5 6')
    assert c.name == "double" and c.args["times"] >= 2


def test_type_quotes():
    c = ok('type "hello world"')
    assert c.args["text"] == "hello world"
    c = ok(r'type "say \"hi\" to me"')
    assert c.args["text"] == 'say "hi" to me'
    c = ok(r'type "back\\slash"')
    assert c.args["text"] == "back\\slash"


def test_press():
    c = ok("press ctrl+shift+tab")
    assert c.args["combo"] == ["ctrl", "shift", "tab"]
    c = ok("press win")
    assert c.args["combo"] == ["win"]
    c = ok("press enter")
    assert c.args["combo"] == ["enter"]
    c = ok("press a")
    assert c.args["combo"] == ["a"]


def test_hold_release():
    c = ok("hold ctrl")
    assert c.args["key"] == "ctrl"
    c = ok("hold mouse")
    assert c.args["mouse_button"] == "left"
    c = ok("hold mouse right")
    assert c.args["mouse_button"] == "right"
    c = ok("release mouse middle")
    assert c.args["mouse_button"] == "middle"


def test_scroll_drag_move_wait():
    c = ok("scroll 100 200 0 3")
    assert (c.args["x"], c.args["y"], c.args["dx"], c.args["dy"]) == (
        100, 200, 0, 3)
    c = ok("drag 1 2 3 4")
    assert (c.args["x1"], c.args["y1"], c.args["x2"], c.args["y2"]) == (
        1, 2, 3, 4)
    c = ok("move 0 0")
    assert (c.args["x"], c.args["y"]) == (0, 0)
    c = ok("wait 250")
    assert c.args["ms"] == 250


def test_say_done_open_point():
    c = ok('say "short reply"')
    assert c.args["text"] == "short reply"
    c = ok('done "summary text"')
    assert c.args["summary"] == "summary text"
    c = ok('done')
    assert c.args["summary"] == ""
    c = ok('open "https://example.com"')
    assert c.args["target"] == "https://example.com"
    c = ok('open "Notepad"')
    assert c.args["target"] == "Notepad"
    c = ok('point 44 55 "the button"')
    assert (c.args["x"], c.args["y"], c.args["label"]) == (44, 55, "the button")


def test_bad_lines():
    for line in ["", "  # comment", "frobnicate 1 2",
                 "click ten twenty", "click 1",
                 'type no-quotes', 'say "unterminated',
                 "press ctrl+", "hold", "wait -5",
                 "click 1 2 sidebutton"]:
        try:
            parse_line(line)
        except CommandError:
            continue
        raise AssertionError(f"should have failed: {line!r}")


def test_acting():
    assert ok("click 1 1").acting()
    assert ok('type "x"').acting()
    assert ok("press enter").acting()
    assert ok('open "a"').acting()
    assert ok('say "x"').acting() is False
    assert ok('done').acting() is False
    assert ok("release ctrl").acting() is False
