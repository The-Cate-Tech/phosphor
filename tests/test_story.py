# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.0: characters and stories. Cards are Markdown anyone can read and edit; a
handoff is the card plus the conversation, and loads back to continue the story."""

import pytest

from phosphor import story
from phosphor.textproc import TurnGuard

ANA = story.Card(
    name="Ana Ruiz", mode="roleplay", you_name="Marcus Hale",
    who="A night-shift homicide detective in 1987 Miami, twelve years on the job.",
    voice="Short sentences. Dry. Calls everyone 'friend' when she's angry.\n"
          "Example: \"You've got thirty seconds, friend.\"",
    wants="To close the Delgado case before her captain buries it.",
    never="Takes a bribe. Says 'okay'.",
    world="1987 Miami: neon, humidity, cocaine money, a police department half on the take.",
    scene="The interrogation room, 3 a.m. The air conditioning is broken.",
    you="A nervous accountant who knows where the money went.",
    opening="Ana drops a file on the table. \"Sit.\"",
    memory="Marcus was picked up outside the Delgado warehouse with a ledger page.")


def test_a_card_is_markdown_that_reads_back_the_same():
    md = story.to_markdown(ANA)
    assert md.startswith("# Ana Ruiz\n") and "- Mode: role-play" in md
    assert "- You play: Marcus Hale" in md and "## How they talk" in md
    card, transcript = story.parse(md)
    assert card == ANA and transcript == []


def test_a_hand_edited_card_is_read_leniently():
    text = """# Brother Cadfael

- mode: Screenplay
<!-- my notes -->
## Who they are
A monk and herbalist in 1140s Shrewsbury.

## Something I added myself
ignored

## story so far
He found the body by the mill.
"""
    card, _ = story.parse(text)
    assert card.name == "Brother Cadfael" and card.mode == "screenplay"
    assert card.who == "A monk and herbalist in 1140s Shrewsbury."
    assert card.memory == "He found the body by the mill." and card.you_name == ""


def test_a_handoff_holds_the_whole_story_and_loads_back():
    talk = [("user", "I didn't take anything.\nI swear."), ("assistant", "Ana leans in. \"Friend.\""),
            ("user", "Okay, okay. The ledger was in the Buick.")]
    md = story.handoff(ANA, talk)
    assert md.startswith("# Ana Ruiz: a story, ") and "- Character: Ana Ruiz" in md
    assert "**Marcus Hale:** I didn't take anything.\nI swear." in md
    assert "**Ana Ruiz:** Ana leans in." in md
    card, back = story.parse(md)
    assert card.name == "Ana Ruiz" and card.memory == ANA.memory and card.you_name == "Marcus Hale"
    assert back == talk


def test_each_mode_tells_the_model_its_job():
    rp = story.system_prompt(ANA)
    assert rp.startswith("This is a role-play. You are Ana Ruiz.")
    assert "never write Marcus Hale's words, actions, thoughts or feelings" in rp
    assert "How Ana Ruiz talks (a guide to the voice; write new lines in it, don't repeat " \
           "these word for word): Short sentences." in rp
    assert "actions written in the third person." in rp and "leans in" not in rp
    assert "The story so far (keep to it): Marcus was picked up" in rp
    assert "The user's character (Marcus Hale): A nervous accountant" in rp
    sp = story.system_prompt(story.Card(name="Ana Ruiz", mode="screenplay", scene="A diner."))
    assert "standard screenplay format" in sp and "INT. or EXT." in sp
    assert "never write" not in sp  # the writer directs: every character is the model's
    cw = story.system_prompt(story.Card(name="Ana Ruiz", mode="cowrite"))
    assert "co-writing a story" in cw and "author" in cw
    # nothing that made models act up in 0.5.0: no talk of voices, apps or "the user might say"
    for p in (rp, sp, cw):
        assert "voice partner" not in p and "if the user says" not in p.lower()


def test_the_guard_stops_the_model_writing_your_character():
    assert story.guard_names(ANA) == ("Marcus Hale",)
    assert story.guard_names(story.Card(mode="screenplay", you_name="Marcus")) == ()
    for text in ["Ana waits.\nMarcus Hale: I'll talk.", "Ana waits.\n**Marcus Hale:** fine",
                 "Ana waits.\nMARCUS HALE: fine"]:
        g = TurnGuard(story.guard_names(ANA))
        assert g.feed(text) + g.flush() == "Ana waits." and g.stopped
    g = TurnGuard(story.guard_names(ANA))
    assert "Marcus Hale: he" in g.feed("She nods at Marcus Hale: he knows.") + g.flush()


def test_the_library_keeps_cards_as_files(tmp_path, monkeypatch):
    monkeypatch.setattr(story, "DATA_DIR", tmp_path)
    path = story.save(ANA)
    assert path.name == "ana-ruiz.md" and path.read_text() == story.to_markdown(ANA)
    story.save(story.Card(name="Brother Cadfael", mode="cowrite"))
    assert [c.name for c in story.library()] == ["Ana Ruiz", "Brother Cadfael"]
    assert story.find("ana").name == "Ana Ruiz" and story.find("Brother Cadfael").mode == "cowrite"
    story.delete(ANA)
    assert [c.name for c in story.library()] == ["Brother Cadfael"]
    assert story.slug("Ána Ruíz!") == "ana-ruiz"


def test_the_story_so_far_is_asked_for_without_thinking_or_tools():
    sent = {}

    class Client:
        def stream_chat(self, msgs, **kw):
            sent.update(kw, msgs=msgs)

            def gen():
                yield "answer", "Marcus admitted the ledger "
                yield "answer", "was in the Buick."
                yield "done", {}
            return gen()  # a generator has close(), like the real stream
    note = story.remember(Client(), ANA, [{"role": "user", "content": "It's in the Buick."},
                                          {"role": "assistant", "content": "Ana writes it down."}],
                          {"temperature": 1.0})
    assert note == "Marcus admitted the ledger was in the Buick."
    assert sent["reasoning_effort"] == "none" and sent["tools"] is None
    assert sent["temperature"] == 0.7
    assert sent["msgs"][0]["role"] == "system" and "Ana Ruiz" in sent["msgs"][0]["content"]
    assert "continuity note" in sent["msgs"][-1]["content"]
    assert "add nothing new and guess nothing" in sent["msgs"][-1]["content"]
    assert ANA.memory in sent["msgs"][-1]["content"]


@pytest.mark.parametrize("mode", ["role-play", "roleplay", "Co-write", "screenplay"])
def test_mode_names_are_read_however_they_are_written(mode):
    card, _ = story.parse(f"# X\n- Mode: {mode}\n")
    assert card.mode in story.MODES


# ------------------------------------------------------------------ in the window

from test_commands import app, pump, win  # noqa: E402,F401  (the real window fixture)


@pytest.fixture
def lib(tmp_path, monkeypatch):
    from phosphor.ui import window as window_mod
    monkeypatch.setattr(story, "DATA_DIR", tmp_path)
    monkeypatch.setattr(window_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(window_mod.MainWindow, "stories_dir", lambda self: tmp_path / "stories")
    story.save(ANA)
    return tmp_path


def _settle(app):
    pump(app, lambda: False, timeout=0.2)


def test_a_character_is_used_and_put_away(app, win, lib):
    win.engine.clear_history()
    win._send_text("/character ana")
    _settle(app)
    assert win.character.name == "Ana Ruiz"
    assert win.engine.settings["system_prompt"] == story.system_prompt(ANA)
    assert win.engine.guard_names == ("Marcus Hale",)
    assert win.engine.settings["temperature"] == 1.0
    assert win.character_btn.isChecked() and "ANA RUIZ" in win.character_btn.text()
    assert not any(b.isChecked() for b in win.task_btns.values())
    # the opening line starts the story
    assert win.engine.history[0] == {"role": "assistant", "content": ANA.opening}
    # a story has no "today's date" (unless the web tools are on: they need it)
    win.engine.tools_enabled = False
    assert "Today" not in win.engine.system_prompt()
    assert (lib / "character.json").exists()
    # a task button puts it away
    win.task_btns["code"].click()
    _settle(app)
    assert win.character is None and win.engine.guard_names == ()
    assert win.engine.settings["system_prompt"] != story.system_prompt(ANA)
    assert not (lib / "character.json").exists()
    win.set_task(None, say=False)


def test_the_character_comes_back_after_a_restart(app, win, lib):
    import json
    (lib / "character.json").write_text(json.dumps({"slug": "ana-ruiz"}))
    win.character = None
    win._restore_character()
    assert win.character is not None and win.character.name == "Ana Ruiz"
    win.clear_character(say=False)


def test_a_story_saves_as_one_file_and_continues_from_it(app, win, lib, tmp_path):
    win.engine.clear_history()
    win.use_character(story.find("ana"), say=False, opening=True)
    win.engine.history += [{"role": "user", "content": "The ledger's in the Buick."},
                           {"role": "assistant", "content": "Ana writes it down. \"Friend.\""}]
    win._send_text(f"/story save {tmp_path / 'night-one.md'}")
    _settle(app)
    saved = (tmp_path / "night-one.md").read_text()
    assert "**Marcus Hale:** The ledger's in the Buick." in saved and "## Story so far" in saved
    # edited in a text editor: the story went off the rails, fix the last line
    fixed = saved.replace("Ana writes it down.", "Ana slams the file shut.")
    (tmp_path / "night-one.md").write_text(fixed)
    win.clear_character(say=False)
    win.engine.clear_history()
    win._send_text(f"/story load {tmp_path / 'night-one.md'}")
    _settle(app)
    assert win.character.name == "Ana Ruiz"
    assert win.engine.history[-1]["content"].startswith("Ana slams the file shut.")
    assert [m["role"] for m in win.engine.history] == ["assistant", "user", "assistant"]
    win.clear_character(say=False)


def test_updating_the_story_so_far(app, win, lib, monkeypatch):
    win.use_character(story.find("ana"), say=False, opening=False)
    monkeypatch.setattr(win, "server_online", lambda: True)
    monkeypatch.setattr(story, "remember", lambda *a, **k: "Marcus gave up the Buick.")
    got = []
    win.remember_story(got.append)
    pump(app, lambda: bool(got), timeout=3)
    assert got == ["Marcus gave up the Buick."]
    assert win.character.memory == "Marcus gave up the Buick."
    assert "The story so far (keep to it): Marcus gave up the Buick." in win.engine.settings["system_prompt"]
    assert story.find("ana").memory == "Marcus gave up the Buick."  # kept in the library
    win.clear_character(say=False)


def test_the_editor_makes_and_uses_cards(app, win, lib):
    from phosphor.ui.characterdlg import CharacterDialog
    d = CharacterDialog(win)
    d._new()
    d.name.setText("Brother Cadfael")
    d.mode.setCurrentIndex(d.mode.findData("cowrite"))
    d.boxes["who"].setPlainText("A monk and herbalist.")
    d.boxes["opening"].setPlainText("The bell for Vespers rang.")
    assert d.dirty and d.save_btn.text() == "SAVE *"
    win.engine.history.append({"role": "user", "content": "old conversation"})
    d._use(new=True)  # NEW STORY: saved, the old conversation forgotten, the opening shown
    assert story.find("cadfael").who == "A monk and herbalist."
    assert win.character.name == "Brother Cadfael" and win.engine.guard_names == ()
    assert win.engine.history == [{"role": "assistant", "content": "The bell for Vespers rang."}]
    assert "co-writing a story" in win.engine.settings["system_prompt"]
    # renaming moves the file
    d.name.setText("Cadfael of Shrewsbury")
    d._save()
    assert story.find("cadfael-of-shrewsbury") is not None
    assert not (lib / "characters" / "brother-cadfael.md").exists()
    assert win.character.name == "Cadfael of Shrewsbury"
    d._off()
    assert win.character is None
    d.dirty = False
    d.reject()


# ------------------------------------------------------------------ screenplays (0.18.3)

# what Qwen3 1.7B really wrote, faults and all (docs/DECISIONS.md, 0.18.3)
MESSY = """INT. THE DINER - NIGHT

The rain taps against the window.

Lena
(looking up) You got any coffee?

(She reaches for the envelope, her fingers trembling.)

LENA
(looking at the envelope under her cup)
You left it here.

STRANGER
(quietly)
I don't drink coffee.

[EXT. PARKING LOT - NIGHT]

**A black SUV pulls in.**

CUT TO: INT. DINER - KITCHEN - CONTINUOUS

DRIVER (V.O.)
Lena, it's me.
"""


def test_a_messy_script_becomes_clean_fountain():
    out = story.tidy_screenplay(MESSY)
    assert "LENA\n(looking up)\nYou got any coffee?" in out  # name in capitals, split
    assert "\nShe reaches for the envelope, her fingers trembling.\n" in out  # action, not ( )
    assert "LENA\n(looking at the envelope under her cup)\nYou left it here." in out
    assert "STRANGER\n(quietly)\nI don't drink coffee." in out
    assert "\nEXT. PARKING LOT - NIGHT\n\nA black SUV pulls in.\n" in out  # no brackets, no **
    assert "\nCUT TO:\n\nINT. DINER - KITCHEN - CONTINUOUS\n" in out
    assert "DRIVER (V.O.)\nLena, it's me." in out
    assert "\n\n\n" not in out and "[" not in out


def test_a_clean_script_is_left_as_it_is():
    clean = "INT. DINER - NIGHT\n\nRain.\n\nLENA\n(dry)\nWe're closed.\n"
    assert story.tidy_screenplay(clean) == clean


def test_the_screenplay_file_has_a_title_page_and_only_the_script():
    card = story.Card(name="Night Shift", mode="screenplay", world="Miami, now.")
    talk = [("assistant", "INT. DINER - NIGHT\n\nRain."), ("user", "[make it darker]"),
            ("assistant", "LENA\nWe're closed.")]
    f = story.fountain(card, talk, author="Dennis")
    head, _, body = f.partition("\n\n")
    assert head.splitlines()[0] == "Title: Night Shift" and "Author: Dennis" in head
    assert "make it darker" not in f  # directions aren't script
    assert body.startswith("INT. DINER - NIGHT") and body.rstrip().endswith("We're closed.")
    assert story.fountain_name(card).endswith(".fountain")
    # no scene heading first: FADE IN, as scripts begin
    assert "FADE IN:" in story.fountain(card, [("assistant", "Rain falls.")])


def test_the_screenplay_prompt_spells_out_the_format():
    sp = story.system_prompt(story.Card(name="Lena", mode="screenplay"))
    assert "never in parentheses" in sp and "DAY, NIGHT" in sp and "(V.O.)" in sp
    rp = story.system_prompt(ANA)
    assert "Never repeat a line" in rp and "moves the scene forward" in rp


def test_a_story_sends_its_sampler_and_a_task_change_takes_it_away(app, win, lib):
    from phosphor import models
    win.use_character(story.find("ana"), say=False, opening=False)
    assert win.engine.settings["sampler"] == models.story_sampler(win.engine_name())
    win.clear_character(say=False)
    assert not win.engine.settings.get("sampler")
    win.set_task("story", say=False)
    assert win.engine.settings["sampler"]
    win.set_task(None, say=False)
    assert not win.engine.settings.get("sampler")


def test_only_llama_server_gets_dry():
    from phosphor import models
    assert "dry_multiplier" in models.story_sampler("llamacpp")
    assert models.story_sampler("llamacpp")["dry_penalty_last_n"] >= 0  # llama-server refuses -1
    other = models.story_sampler("lmstudio")
    assert "dry_multiplier" not in other and other["top_p"] == 0.95


def test_the_sampler_reaches_the_request():
    from phosphor import llm
    import json as _json
    sent = {}

    class Fake(llm.StrataClient):
        pass
    c = Fake("http://127.0.0.1:9", "m")
    import urllib.request

    def fake_open(req, timeout=0):
        sent.update(_json.loads(req.data))
        raise OSError("stop here")
    orig = urllib.request.urlopen
    urllib.request.urlopen = fake_open
    try:
        try:
            list(c.stream_chat([{"role": "user", "content": "hi"}], sampler={"min_p": 0.05, "top_p": None}))
        except Exception:
            pass
    finally:
        urllib.request.urlopen = orig
    assert sent.get("min_p") == 0.05 and "top_p" not in sent


def test_save_screenplay_from_the_window(app, win, lib, tmp_path):
    card = story.Card(name="Night Shift", mode="screenplay")
    story.save(card)
    win.use_character(story.find("night-shift"), say=False, opening=False)
    win.engine.history += [{"role": "user", "content": "Open on the diner."},
                           {"role": "assistant", "content": "INT. DINER - NIGHT\n\nLena\n(dry) We're closed."}]
    win._send_text(f"/story screenplay {tmp_path / 'ns'}")
    _settle(app)
    f = (tmp_path / "ns.fountain").read_text()
    assert "Title: Night Shift" in f and "LENA\n(dry)\nWe're closed." in f
    win.clear_character(say=False)
