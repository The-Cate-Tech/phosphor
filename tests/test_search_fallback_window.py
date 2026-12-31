# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.21.0: the search fallback in the real window: the switch, its notice, the TOOLS menu
and the note while Phosphor Search is asked. What happens to a search is in
test_search_fallback.py, which needs no window (and so also runs where the window's own
tests can't, such as a distribution's build without the gguf module)."""

import sys

import pytest

from phosphor import tools

from test_commands import app, pump, win  # noqa: E402,F401  (the real window)
from test_network import answer  # noqa: E402,F401  (the notice, answered by the test)
from test_search_fallback import refusing, search  # noqa: E402,F401  (the stand-in app)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the apps are Linux packages")

def _notes(w) -> str:
    return " ".join(w.log.toPlainText().split())


@pytest.mark.web_notice
def test_the_switch_goes_on_only_while_search_is_linked_and_asks_once(app, win, answer, search):  # noqa: F811
    win.app_links = search.links
    box = win.engine.toolbox
    assert box.search_fallback == win._search_through_app  # the window gave it its way in
    win.commands.handle("/search fallback on")
    assert not tools.search_fallback() and answer.shown == []
    assert "Not switched on. Phosphor Search isn't linked yet" in _notes(win)
    assert "/apps link search" in _notes(win) and "phosphor-search link on" in _notes(win)
    search.link()
    answer.reply = False  # reads the notice and says no
    win.commands.handle("/search fallback on")
    assert answer.shown == [[tools.FALLBACK]] and not tools.search_fallback()
    assert "Left off" in _notes(win)
    win.commands.handle("/search fallback on")  # answered once: it isn't shown again
    assert len(answer.shown) == 1 and tools.search_fallback()
    assert "the answer says so and names the site that answered" in _notes(win)
    assert "phosphor-search link on in a terminal, once" in _notes(win)
    win.commands.handle("/search fallback")
    assert "The fallback is on: when a web search fails, Phosphor Search is asked for" in " ".join(
        "\n".join(str(a[0]) for k, a in win.term.tape.events if k == "print").split())
    win.commands.handle("/search fallback off")
    assert not tools.search_fallback()
    win.commands.handle("/search fallback maybe")
    assert not tools.search_fallback()
    win.term.tape.events.clear()
    win.commands.handle("/search")  # the plain command says where it stands, too
    said = " ".join("\n".join(str(a[0]) for k, a in win.term.tape.events if k == "print").split())
    assert "The fallback is off: when DuckDuckGo refuses, Wikipedia's search is asked and " \
           "nothing else. Phosphor Search, a browser that keeps nothing, can be the last " \
           "resort. /search fallback on, or off, changes it." in said
    # linked for this computer, and the model in use runs on another: the switch is a
    # standing choice, so it goes on, and says that it isn't used with this model
    search.links.where = lambda: "gpu-box.example"
    win.commands.handle("/search fallback on")
    assert tools.search_fallback()
    assert "Not used with the model in use, though: the model runs on gpu-box.example" in _notes(win)


@pytest.mark.web_notice
def test_the_tools_menu_has_the_switch_next_to_the_search_choice(app, win, answer, search):  # noqa: F811
    from PySide6.QtGui import QAction
    from phosphor.ui.window import tools_menu
    win.app_links = search.links

    def entry():
        menu = tools_menu(win)
        act = menu.findChild(QAction, "searchFallback")
        titles = [a.text() for a in menu.actions()]
        assert titles.index("Web search goes to") + 1 == titles.index(act.text())
        return act

    act = entry()
    assert act.isCheckable() and not act.isChecked() and "isn't linked yet" in act.toolTip()
    act.trigger()  # not linked: it says how, and stays off
    assert not tools.search_fallback() and answer.shown == []
    search.link()
    entry().trigger()
    assert answer.shown == [[tools.FALLBACK]] and tools.search_fallback()
    act = entry()
    assert act.isChecked() and act.text() == "If a web search fails, ask Phosphor Search"
    search.links.set_linked(search.app, False)  # unlinked afterwards: on, and not used
    assert entry().text().endswith("(not used now)")
    entry().trigger()  # and it can always be switched off
    assert not tools.search_fallback()


def test_the_window_asks_search_and_says_so_while_it_waits(app, win, search, refusing):  # noqa: F811
    win.app_links = search.links
    search.link()
    tools.set_search_fallback(True)
    out = win.engine.toolbox.call("web_search", {"query": "rocky linux release"})
    assert out.startswith("Through Phosphor Search, from Startpage: DuckDuckGo didn't answer")
    assert pump(app, lambda: "Phosphor Search is being asked instead" in _notes(win))
    # and what the person sees of the result names both, uncut
    win._on_tool_result("web_search", out)
    assert "2 results · Through Phosphor Search, from Startpage: DuckDuckGo didn't answer this " \
           "search." in _notes(win)
    assert search.calls() == [["search", {"query": "rocky linux release"}]]
