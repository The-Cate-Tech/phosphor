# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.10: /net (what Phosphor and the programs it started are connected to, read from
/proc) and the notice of what the web tools send, shown before they are first used."""

import socket

import pytest

from phosphor import netview, tools
from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import printed


# ------------------------------------------------------------------ reading /proc

def test_addresses_are_read_in_the_kernels_byte_order():
    assert netview._hex_ip("0100007F") == "127.0.0.1"
    assert netview._hex_ip("6566656C") == "108.101.102.101"
    assert netview._hex_ip("00000000000000000000000001000000") == "::1"


def test_where_an_address_is():
    c = netview.classify
    assert c("127.0.0.1", 8080) == "this computer"
    assert c("127.0.0.53", 53) == "DNS lookup (this computer)"
    assert c("100.101.102.103", 8765) == "Tailscale"
    assert c("fd7a:115c:a1e0::1", 1) == "Tailscale"
    assert c("192.168.1.5", 80) == "home network"
    assert c("::ffff:10.0.0.1", 22) == "home network"
    assert c("9.9.9.9", 53) == "DNS lookup (outside)"
    assert c("203.0.113.9", 443) == "internet"
    assert c("0.0.0.0", 8080, listening=True) == "every network"


def _fake_proc(tmp_path, me=4242, child=4343):
    """A /proc with Phosphor (me), the llama-server it started (child) and a stranger."""
    proc = tmp_path / "proc"
    (proc / "net").mkdir(parents=True)
    head = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
    (proc / "net" / "tcp").write_text(
        head
        # llama-server listening on 127.0.0.1:8080 (inode 101)
        + "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 101\n"
        # Phosphor to 203.0.113.9:443, established (inode 102)
        + "   1: 0F00000A:D431 097100CB:01BB 01 00000000:00000000 00:00000000 00000000  1000        0 102\n"
        # the stranger's connection (inode 999): not ours, never listed
        + "   2: 0F00000A:D432 097100CB:01BB 01 00000000:00000000 00:00000000 00000000  1000        0 999\n")
    for name in ("tcp6", "udp6"):
        (proc / "net" / name).write_text(head)
    (proc / "net" / "udp").write_text(
        head + "   0: 0F00000A:8F1A 0100007F:0035 01 00000000:00000000 00:00000000 00000000  1000        0 103\n")
    for pid, ppid, comm, inodes in ((me, 1, "phosphor", [102, 103]), (child, me, "llama-server", [101]),
                                    (5555, 1, "firefox", [999])):
        d = proc / str(pid)
        (d / "fd").mkdir(parents=True)
        (d / "comm").write_text(comm + "\n")
        (d / "stat").write_text(f"{pid} ({comm}) S {ppid} 0 0 0\n")
        for i, inode in enumerate(inodes):
            (d / "fd" / str(i + 3)).symlink_to(f"socket:[{inode}]")
        (d / "fd" / "0").symlink_to("/dev/null")
    return str(proc)


def test_only_phosphors_own_programs_are_listed(tmp_path):
    proc = _fake_proc(tmp_path)
    pids = netview.descendants(4242, proc)
    assert sorted(pids) == [4242, 4343]  # Phosphor and what it started, not the stranger
    conns = netview.snapshot(pids, proc)
    by = {(c.program, c.remote[0]) for c in conns}
    assert ("llama-server", "0.0.0.0") in by and ("phosphor", "203.0.113.9") in by
    assert all(c.pid != 5555 for c in conns)
    lines = "\n".join(netview.describe(conns, me=4242))
    assert "phosphor (Phosphor itself), pid 4242" in lines
    assert "listening on 127.0.0.1:8080 tcp: reachable from this computer" in lines
    assert "203.0.113.9:443: internet, established   ← leaves this computer" in lines
    assert "udp to 127.0.0.1:53: DNS lookup (this computer)" in lines


def test_the_watch_notes_each_connection_once_and_writes_it_down(tmp_path):
    proc = _fake_proc(tmp_path)
    log = tmp_path / "network-watch.csv"
    watch = netview.Watch(log)
    pids = netview.descendants(4242, proc)
    first = watch.sample(pids, proc)
    # the listening socket and the loopback one are not news; the outside one is
    assert [(c.program, c.remote) for c in first if c.outside] == [("phosphor", ("203.0.113.9", 443))]
    assert all(not c.listening for c in first)
    assert watch.sample(pids, proc) == []  # seen already
    rows = log.read_text().splitlines()
    assert rows[0] == "time,program,pid,proto,remote,where"
    assert any("203.0.113.9:443,internet" in r for r in rows[1:])


def test_a_real_socket_of_this_process_is_found():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    try:
        conns = netview.snapshot(netview.phosphor_pids())
        port = srv.getsockname()[1]
        assert any(c.listening and c.local == ("127.0.0.1", port) for c in conns)
    finally:
        srv.close()


# ------------------------------------------------------------------ /net in the window

def test_net_reports_and_watches(app, win):
    win.commands.handle("/net")
    text = printed(win)
    assert "## NETWORK" in text and "nothing is sent" in text
    assert "A model file can't connect to anything" in text
    win.commands.handle("/net watch")
    assert win._net_watch is not None and win._net_timer.isActive()
    assert "Watching the network" in printed(win)
    win.commands.handle("/net stop")
    assert win._net_watch is None
    assert "## NETWORK WATCH:" in printed(win)


# ------------------------------------------------------------------ the notice

def test_every_web_tool_has_a_notice_and_the_text_is_true():
    web = [t.name for t in tools.BUILTIN if t.group == "web"]
    assert sorted(web) == sorted(tools.WEB_NOTICE)
    text = tools.web_notice_text(web)
    assert "DuckDuckGo" in text and "en.wikipedia.org" in text and "vatican.va" in text
    # vatican.va doesn't get the question: matching happens on this computer
    assert "not your question" in tools.WEB_NOTICE["vatican_documents"]


@pytest.fixture
def answer(monkeypatch):
    """The notice, answered by the test: answer.reply = True/False; answer.shown lists
    the tools each notice was about."""
    from phosphor.ui import window as window_mod

    class A:
        reply = True
        shown: list = []

    a = A()
    a.shown = []
    monkeypatch.setattr(window_mod, "web_notice_dialog",
                        lambda parent, names, yes, no, done: (a.shown.append(list(names)),
                                                              done(a.reply)))
    return a


@pytest.mark.web_notice
def test_the_notice_shows_once_at_start_and_keep_leaves_them_on(app, win, answer):
    win._startup_web_notice()
    assert answer.shown and set(answer.shown[0]) == set(tools.WEB_NOTICE)
    assert all(win.engine.toolbox.modes[n] == "auto" for n in tools.WEB_NOTICE)
    win._startup_web_notice()
    assert len(answer.shown) == 1  # answered: not again


@pytest.mark.web_notice
def test_turning_them_off_from_the_notice(app, win, answer):
    answer.reply = False
    win._startup_web_notice()
    assert all(win.engine.toolbox.modes[n] == "off" for n in tools.WEB_NOTICE)
    assert "nothing leaves this computer" in win.log.toPlainText()


@pytest.mark.web_notice
def test_switching_a_web_tool_on_asks_first(app, win, answer):
    box = win.engine.toolbox
    box.set_mode("wikipedia", "off")
    answer.reply = False
    win.commands.handle("/tools wikipedia on")
    assert answer.shown == [["wikipedia"]] and box.modes["wikipedia"] == "off"  # kept off
    tools._notice_path().unlink()  # as if never asked
    answer.reply = True
    win.commands.handle("/tools wikipedia on")
    assert box.modes["wikipedia"] == "on"
    win.commands.handle("/tools wikipedia off")
    win.commands.handle("/tools wikipedia on")  # answered once: no second notice
    assert len(answer.shown) == 2 and box.modes["wikipedia"] == "on"


@pytest.mark.web_notice
def test_the_master_switch_asks_before_tools_go_on(app, win, answer):
    win._enable_tools(False)
    answer.reply = False
    win.set_tools_enabled(True)
    assert not win.engine.tools_enabled and answer.shown
    tools._notice_path().unlink()
    answer.reply = True
    win.set_tools_enabled(True)
    assert win.engine.tools_enabled


def test_switching_off_never_asks(app, win, answer):
    win.commands.handle("/tools web off")
    win.set_tools_enabled(False)
    assert answer.shown == []


def _notices(win):
    from PySide6.QtWidgets import QMessageBox
    return [b for b in win.findChildren(QMessageBox)
            if b.objectName() == "webNotice" and b.isVisible()]


@pytest.mark.web_notice
def test_the_start_up_notice_is_on_a_timer_with_a_name(app, win, answer):
    """0.21.0: the window fixture stops this timer, so that a test about the notice isn't
    overtaken by it on a slow machine (on GitHub's runner it opened a real notice before
    the stand-in above was in place, and the test's own notice was then skipped)."""
    timer = win._web_notice_timer
    assert timer.isSingleShot() and timer.interval() == 800 and not timer.isActive()
    timer.timeout.emit()  # what it does when it fires
    assert answer.shown and set(answer.shown[0]) == set(tools.WEB_NOTICE)


@pytest.mark.web_notice
def test_a_notice_closed_by_its_corner_is_no_answer_and_comes_again(app, win):
    """Found for 0.21.0, with the real notice and not a stand-in: closed by its corner it
    told nobody, the window went on believing a notice was open, and no notice could be
    shown until Phosphor was started again. Switching a web tool on then did nothing."""
    from PySide6.QtWidgets import QMessageBox
    box = win.engine.toolbox
    box.set_mode("wikipedia", "off")
    win.commands.handle("/tools wikipedia on")
    (first,) = _notices(win)
    first.close()  # the corner's X
    assert not win._web_notice_open
    assert box.modes["wikipedia"] == "off" and "wikipedia" not in tools.notice_seen()
    win.commands.handle("/tools wikipedia on")  # asked again, as if never asked
    (second,) = _notices(win)
    yes = next(b for b in second.buttons() if second.buttonRole(b) == QMessageBox.AcceptRole)
    yes.click()
    assert box.modes["wikipedia"] == "on" and "wikipedia" in tools.notice_seen()
    assert not win._web_notice_open and _notices(win) == []  # an answer is told once


@pytest.mark.web_notice
def test_esc_on_a_notice_is_its_no_button(app, win):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    box = win.engine.toolbox
    box.set_mode("wikipedia", "off")
    win.commands.handle("/tools wikipedia on")
    (notice,) = _notices(win)
    QTest.keyClick(notice, Qt.Key_Escape)
    assert not win._web_notice_open and box.modes["wikipedia"] == "off"
    assert "wikipedia" in tools.notice_seen()  # "no" is an answer: it isn't asked again
    win.commands.handle("/tools wikipedia on")
    assert _notices(win) == [] and box.modes["wikipedia"] == "on"


@pytest.mark.web_notice
@pytest.mark.welcome
def test_at_a_first_start_the_notice_waits_for_the_welcome(app, win, answer):
    """0.21.0. Seen with the packaged app, a first start on GNOME's compositor and one on
    KDE's: a tenth of a second after "Welcome to Phosphor" opened, the notice about the web
    tools opened on top of it. One question at a time now: the welcome, the set-up offer,
    then the notice."""
    assert pump(app, lambda: getattr(win, "_welcome", None) is not None
                and win._welcome.isVisible(), 10)
    timer = win._web_notice_timer
    timer.timeout.emit()  # what the timer does when it fires
    assert answer.shown == [] and timer.isActive()  # not now: it asks again in a moment
    timer.stop()
    win._welcome.later.click()  # the welcome is answered
    assert pump(app, lambda: not win._first_questions, 10)
    timer.timeout.emit()
    assert answer.shown and set(answer.shown[0]) == set(tools.WEB_NOTICE)


@pytest.mark.web_notice
def test_the_notice_waits_for_the_set_up_offer_too(app, win, answer, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    seen = []

    def opened(box):  # the offer is open, and the notice's timer fires
        seen.append(box.windowTitle())
        win._web_notice_timer.timeout.emit()
        seen.append(list(answer.shown))
        return 0

    monkeypatch.setattr(QMessageBox, "exec", opened)
    win._first_questions = True  # as the start leaves it until the offer is answered
    win.offer_setup([("voice", "the voice")])
    assert seen == ["Set up Phosphor", []]  # not on top of the offer
    assert not win._first_questions  # answered: the notice may come
    win._web_notice_timer.stop()
    win._web_notice_timer.timeout.emit()
    assert answer.shown and set(answer.shown[0]) == set(tools.WEB_NOTICE)


@pytest.mark.web_notice
def test_a_notice_that_nobody_releases_is_shown_anyway(app, win, answer):
    """The web tools are on from the first start, and this notice is where a person is
    told what they send. If the welcome's answer never arrives (an error on the way), the
    notice must not be lost with it: with no question open for three seconds, it comes."""
    win._first_questions = True
    timer = win._web_notice_timer
    for _ in range(5):  # nothing is open to wait for
        timer.timeout.emit()
        assert answer.shown == [] and timer.isActive()
        timer.stop()
    timer.timeout.emit()
    assert answer.shown and not win._first_questions


@pytest.mark.web_notice
def test_a_closed_window_never_shows_the_notice(app, win, answer):
    """The startup notice is on a timer: a window closed before it fires shows nothing
    (in the test suite, such notices were left open and slowed every test after them)."""
    win.hide()
    win._startup_web_notice()
    assert answer.shown == []
