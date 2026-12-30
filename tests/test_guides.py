# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.20.0: CH7 knows the other Phosphor apps. Their guides (the real one from Phosphor
Share 0.1.0 is tests/data/phosphor-share.md) are shown after the manual and searched for
the model; the manual's own list of apps answers "which app does that?"."""

import re
from pathlib import Path

import pytest

from phosphor import apps, manual

SHARE = Path(__file__).with_name("data") / "phosphor-share.md"


@pytest.fixture
def guides(tmp_path, monkeypatch):
    monkeypatch.setattr(apps, "CHECK_OWNER", False)
    folder = tmp_path / "guides"
    folder.mkdir()
    (folder / "phosphor-share.md").write_text(SHARE.read_text())
    monkeypatch.setattr(manual, "GUIDES_DIR", folder)
    return folder


def plain(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def test_without_guides_the_manual_is_as_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(manual, "GUIDES_DIR", tmp_path / "none")
    assert manual.guides() == [] and manual.full_text() == manual.text()
    assert manual.all_entries() == manual.entries()
    assert "THE PHOSPHOR APPS ON THIS PC" not in manual.render(100)


def test_a_guide_is_read_in_the_manual_s_layout(guides):
    assert [name for name, _md in manual.guides()] == ["Phosphor Share"]
    got = manual.guide_entries()
    assert len(got) == 10 and all(e.source == "Phosphor Share" for e in got)
    assert all("Share" in e.question for e in got)  # every question names the app
    assert "<!--" not in manual.full_text()  # a note to writers isn't shown to readers
    assert manual.guide_sections() == [
        ("Phosphor Share", "Phosphor Share: sending files between devices")]


def test_ch7_shows_the_guide_and_manual_share_jumps_to_it(guides):
    text = plain(manual.render(100))
    assert "THE PHOSPHOR APPS ON THIS PC" in text
    assert "PHOSPHOR SHARE: SENDING FILES BETWEEN DEVICES" in text
    lines = text.splitlines()
    for word in ("share", "Phosphor Share"):
        at = manual.topic_line(word)
        assert at is not None and "PHOSPHOR SHARE: SENDING FILES" in lines[at]
    at = manual.topic_line("why can't share see my device")
    assert "Why can't Phosphor Share see my device?" in lines[at]


def test_the_model_gets_the_guide_s_answer_and_where_it_is_from(guides):
    extra = manual.for_question("How do I get files from my phone with Phosphor Share?")
    assert "[from the guide of Phosphor Share]" in extra
    assert "Install LocalSend on the phone" in extra
    assert "name the app when you answer" in extra
    # found without the app's name too, when the words are the guide's
    extra = manual.for_question("how do I get files from my phone")
    assert "Install LocalSend on the phone" in extra and "one of them may do" in extra


def test_a_guide_that_changes_is_read_again(guides):
    assert "Zebra" not in manual.full_text()
    path = guides / "phosphor-share.md"
    path.write_text(path.read_text() + "\n### How do I zebra with Phosphor Share?\nZebra it.\n")
    assert len(manual.guide_entries()) == 11
    assert manual.find("zebra share", 1)[0].body == "Zebra it."
    path.unlink()
    assert manual.guide_entries() == [] and manual.find("zebra", 1) == []


def test_a_guide_no_package_installed_is_not_read(guides, monkeypatch):
    """Guides reach the model, so only root's files count (as shipped). Here the test
    runs as whoever it runs as: either the file fails the owner check, or its folder does."""
    monkeypatch.setattr(apps, "CHECK_OWNER", True)
    (guides / "phosphor-share.md").chmod(0o666)
    assert manual.guides() == []


def test_an_oversized_guide_is_left_out(guides):
    (guides / "phosphor-big.md").write_text("## Big\n### Q?\n" + "x" * (manual.MAX_GUIDE + 1))
    assert [n for n, _ in manual.guides()] == ["Phosphor Share"]


def test_escape_codes_in_a_guide_don_t_reach_the_screen_or_the_model(guides):
    (guides / "phosphor-odd.md").write_text(
        "# Phosphor Odd\n## Phosphor Odd: things\n### What is Phosphor Odd?\nIt \x1b[31mis\x07 odd.\n")
    e = next(e for e in manual.guide_entries() if e.source == "Phosphor Odd")
    assert e.body == "It is odd."


# ---------------------------------------------------------------- the list of apps
def test_the_manual_lists_the_suite_one_question_each():
    secs = manual.sections()
    assert secs[-1].startswith(manual.APPS_SECTION)
    listed = [e.question for e in manual.entries() if e.section.startswith(manual.APPS_SECTION)]
    for app in ("Doctor", "Rewind", "Disk", "Share", "Shield", "Scan", "Read", "Doc-Docs", "Notes", "Date",
                "Calculator", "Files", "Convert", "Watch", "Photo", "Film", "React", "Mic",
                "Network", "Terminal", "Host", "Lin2Win", "Petra Installer"):
        assert f"What is Phosphor {app}?" in listed


@pytest.mark.parametrize("question, app", [
    ("which app scans documents?", "Scan"),
    ("how do I edit a video?", "Film"),
    ("how do I undo an update?", "Rewind"),
    ("how do I record my screen?", "React"),
    ("what's wrong with my pc?", "Doctor"),
    ("what can I use to play a film?", "Watch"),
])
def test_a_plain_question_finds_the_app_that_does_it(question, app):
    assert manual.about_an_app(question)
    extra = manual.for_question(question)
    assert f"What is Phosphor {app}?" in extra and "may still need installing" in extra


@pytest.mark.parametrize("question", [
    "what is the capital of France?", "how do I fix my bike?", "why is the sky blue?",
    "can you write a poem about my phone?", "what should I cook for dinner?",
    "how do I back up my marriage?", "can you fix this code?", "how do I play chess?",
    "write a python script to convert a csv file", "explain how a calendar works",
    "can you help me write a letter to my landlord", "how do I send a message to my friend",
    "hello", "thanks, that helped a lot",
])
def test_an_unrelated_question_gets_no_excerpt(question):
    assert not manual.about_an_app(question)
    assert manual.for_question(question) == ""


def test_what_is_phosphor_still_answers_about_this_app():
    got = [e.question for e in manual.find("what is phosphor?", 3)]
    assert got[0] == "What is Phosphor?" and not any("Phosphor Scan" in q for q in got)
