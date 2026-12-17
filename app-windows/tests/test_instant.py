from freefall_win import instant

SW, SH = 1920, 1080
PTR = (400, 300)


def test_scroll_phrases():
    lines = instant.match("scroll down", SW, SH, PTR)
    assert lines == ["scroll 400 300 0 3"]
    assert instant.match("scroll up", SW, SH, PTR) == ["scroll 400 300 0 -3"]
    assert instant.match("scroll down 10", SW, SH, PTR) == \
        ["scroll 400 300 0 10"]
    assert instant.match("scroll down a bit", SW, SH, PTR) == \
        ["scroll 400 300 0 1"]
    assert instant.match("scroll right", SW, SH, PTR) == ["scroll 400 300 3 0"]
    assert instant.match("scroll left 2", SW, SH, PTR) == ["scroll 400 300 -2 0"]


def test_tabs_and_zoom():
    assert instant.match("next tab", SW, SH) == ["press ctrl+tab"]
    assert instant.match("previous tab", SW, SH) == \
        ["press ctrl+shift+tab"]
    assert instant.match("zoom in", SW, SH) == ["press ctrl+="]
    assert instant.match("zoom out", SW, SH) == ["press ctrl+-"]


def test_press_passthrough():
    assert instant.match("press ctrl+t", SW, SH) == ["press ctrl+t"]
    assert instant.match("press alt+f4", SW, SH) == ["press alt+f4"]


def test_clicks_at_pointer():
    assert instant.match("click", SW, SH, PTR) == ["click 400 300"]
    assert instant.match("double click", SW, SH, PTR) == ["double 400 300"]
    assert instant.match("right click", SW, SH, PTR) == \
        ["click 400 300 right"]


def test_type_phrase():
    assert instant.match('type "see you at 5, ok"', SW, SH) == \
        ['type "see you at 5, ok"']
    assert instant.match("type hello", SW, SH) == ['type "hello"']


def test_open_phrases():
    assert instant.match("open github.com/trending", SW, SH) == \
        ['open "https://github.com/trending"']
    assert instant.match("open example.com", SW, SH) == \
        ['open "https://example.com"']
    assert instant.match("open https://example.com", SW, SH) == \
        ['open "https://example.com"']
    assert instant.match("open Notepad", SW, SH) == ['open "Notepad"']
    # Multi-word requests are not instant opens: they go to the model.
    assert instant.match("open the Downloads folder", SW, SH) is None
    assert instant.match("open notepad and type hello", SW, SH) is None


def test_stop_phrase():
    assert instant.match("stop", SW, SH) == [instant.STOP]
    assert instant.match("never mind", SW, SH) == [instant.STOP]


def test_non_instant():
    assert instant.match("search for Jev in the browser", SW, SH) is None
    assert instant.match("", SW, SH) is None


def test_repeat():
    import time
    line = "scroll 400 300 0 3"
    recent = (line, time.time())
    assert instant.match_repeat(recent) == [line]
    old = (line, time.time() - 30)
    assert instant.match_repeat(old) is None
    assert instant.match_repeat(None) is None
