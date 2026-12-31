# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor starts and can be used whatever state its own files are in (0.21.0): after a
power cut, a full disk, a hand edit gone wrong, or a file from another version.

Each case is a real start of the whole app in a scratch home (tests/damaged_state.py),
because what matters is that the window opens, not that one reader copes."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

DRIVER = Path(__file__).with_name("damaged_state.py")
pytestmark = pytest.mark.skipif(os.name != "posix",
                                reason="the scratch home is set the Linux way")


@pytest.mark.parametrize("damage", ["empty", "cut", "binary", "stranger", "types", "types1",
                                    "types2"])
def test_phosphor_starts_on_damaged_files(damage):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    r = subprocess.run([sys.executable, str(DRIVER), damage], capture_output=True, text=True,
                       timeout=300, env=env)
    assert r.returncode == 0, f"{damage}:\n{r.stdout[-600:]}\n{r.stderr[-6000:]}"
    assert f"{damage}: 0 fell over" in r.stdout


def test_a_guide_step_from_another_version_is_kept_and_harmless(tmp_path):
    """firstrun.json from a newer Phosphor (a step this one doesn't know) made every
    guide event raise ValueError: the guide stopped, and the events it hung on with it."""
    from phosphor import firstrun, statefile
    f = tmp_path / "firstrun.json"
    statefile.write_json(f, {"done": ["stats", "a-step-from-the-future", 7, ["x"]]})
    g = firstrun.Guide(f)
    assert g.done == {"stats", "a-step-from-the-future"}
    step = next(s for s in firstrun.STEPS if s.key not in g.done)
    assert [s.key for s in g.mark(step.event)] == [step.key]
    kept = statefile.read_json(f)["done"]
    assert kept[-1] == "a-step-from-the-future" and step.key in kept
    assert kept.index("stats") < kept.index("a-step-from-the-future")
    for junk in ("word", 5, {"a": 1}, None):
        statefile.write_json(f, {"done": junk, "off": junk})
        g = firstrun.Guide(f)
        assert g.done == set() and g.current() is firstrun.STEPS[0]
        g.checklist()


def test_another_pcs_answers_are_read_like_a_strangers(monkeypatch, tmp_path):
    """A paired computer that answers nonsense (another version, a different program on
    that port) costs that computer's models, never the list or a traceback."""
    from phosphor import link, remote, statefile
    monkeypatch.setattr(remote, "_path", lambda: tmp_path / "remotes.json")
    statefile.write_json(tmp_path / "remotes.json", [
        {"name": "Good", "url": "http://100.101.102.103:8765", "token": "t" * 40},
        {"name": 5, "url": "http://100.101.102.104:8765", "token": "t" * 40},
        {"name": "NoScheme", "url": "desktop.tail1234.ts.net", "token": "t" * 40},
        {"name": "UrlIsANumber", "url": 8765, "token": "t" * 40},
        {"name": "NoToken", "url": "http://100.101.102.105:8765", "token": ""},
        "not even an entry", None, 7])
    kept = remote.load()
    assert [(r["name"], r["url"][-8:]) for r in kept] == [("Good", "103:8765"),
                                                         ("Phosphor", "104:8765")]
    answers = {
        "103": [{"id": "a", "size_gb": 4.5, "params": "8B", "quant": "Q4_K_M"},
                {"id": "b", "size_gb": "big", "note": ["x"], "loaded": 1},
                {"id": "c", "size_gb": float("inf")}, {"id": "d", "runs": False},
                {"no": "id"}, "junk", None],
        "104": link.LinkError(502, "isn't a Phosphor Link's answer"),
    }

    def models(self):
        got = answers[self.base.split(":")[1][-3:]]
        if isinstance(got, Exception):
            raise got
        return got

    # an address that can't be one is refused before anything is sent
    with pytest.raises(link.LinkError, match="isn't the address"):
        link.Remote("desktop.tail1234.ts.net", "t").status()
    with pytest.raises(link.LinkError, match="isn't the address"):
        link.Remote(8765, "t").models()
    monkeypatch.setattr(link.Remote, "models", models)
    found = {p.model: p for p in remote.profiles()}
    assert set(found) == {"a", "b", "c"}
    assert found["a"].size_gb == 4.5 and found["b"].size_gb == 0.0 == found["c"].size_gb
    assert "loaded there now" in found["b"].note


def test_the_link_token_and_port_survive_a_damaged_file(monkeypatch, tmp_path):
    from phosphor import link, statefile
    f = tmp_path / "link.json"
    monkeypatch.setattr(link, "_state_path", lambda: f)
    for junk in (-5, "short", "", None, ["a"], True):
        statefile.write_json(f, {"token": junk, "port": junk})
        st = link.load_state()
        tok = link.token(st)
        assert isinstance(tok, str) and len(tok) >= 32  # a fresh one, never a weak one
        assert link.port_of(st) == link.DEFAULT_PORT
        assert statefile.read_json(f)["token"] == tok
        assert f.stat().st_mode & 0o777 == 0o600
    good = link.token(link.load_state())
    assert link.token(link.load_state()) == good  # a good one is kept
    assert link.port_of({"port": 9000}) == 9000
    assert link.port_of({"port": 0}) == link.port_of({"port": 70000}) == link.DEFAULT_PORT


def test_a_damaged_chat_file_is_not_listed_and_never_breaks_the_list(tmp_path):
    from phosphor import link_chats, statefile
    store = link_chats.ChatStore(tmp_path)
    good = store.create("Bread")
    (store.chats_dir / "0000000000000001.json").write_text("")
    (store.chats_dir / "0000000000000002.json").write_text('{"id": "0000000000000002", "mess')
    (store.chats_dir / "0000000000000003.json").write_text("[1, 2]")
    statefile.write_json(store.chats_dir / "0000000000000004.json",
                         {"id": "0000000000000004", "title": 9, "updated": "yesterday",
                          "messages": ["x", {"role": "assistant", "content": ["no"]},
                                       {"role": "assistant", "content": "kept"}, 7],
                          "character": "a word"})
    listed = store.list()
    assert {c["id"] for c in listed} == {good["id"], "0000000000000004"}
    odd = next(c for c in listed if c["id"] == "0000000000000004")
    assert odd["title"] == "9" and odd["preview"] == "kept" and odd["character"] == ""
    chat = store.get("0000000000000004")
    assert [m.get("content") for m in chat["messages"]] == ["", "kept"]
    assert "character" not in chat and chat["title"] == "9"
    link_chats.public_chat(chat)
    link_chats.export_markdown(chat)
    for missing in ("0000000000000001", "0000000000000002", "0000000000000003"):
        with pytest.raises(KeyError):
            store.get(missing)
