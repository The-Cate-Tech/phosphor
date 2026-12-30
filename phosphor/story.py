# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Characters and stories: role-play, co-writing and screenwriting with a local model.

A **card** says who the model plays (or writes), the world and the scene, who you are in
it, and the story so far. Cards are Markdown files in a library (DATA_DIR/characters):
readable and editable in any text editor, on any device, with the headings below being
all Phosphor reads. The same format, with the conversation added under "## Transcript",
is the **handoff**: one document holding a whole story, to keep, to edit when it went off
the rails, and to load again when the model's memory (its context) runs short.

    # Ana Ruiz
    - Mode: role-play
    - You play: Marcus Hale

    ## Who they are
    ## How they talk
    ## What they want
    ## What they never do
    ## World
    ## Scene
    ## You
    ## Opening line
    ## Story so far
    ## Transcript            (handoffs only)
    **Marcus Hale:** ...
    **Ana Ruiz:** ...

Four modes, because they ask different things of a model:
  role-play    it plays the character, and never writes your lines or your actions
  co-write     prose; you are the author and direct it
  screenplay   standard screenplay format; you direct
  chat         an ordinary conversation in the character's voice: no scene, no narration,
               and real questions still get real answers (CH8 CAST)
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, fields
from pathlib import Path

from .config import DATA_DIR

MODES = {"roleplay": "role-play", "cowrite": "co-write", "screenplay": "screenplay",
         "friend": "chat"}  # chat (0.20.0): CH8's cast, and cards of your own in that style
SECTIONS = (  # (field, heading) in the order they are written
    ("who", "Who they are"),
    ("voice", "How they talk"),
    ("wants", "What they want"),
    ("never", "What they never do"),
    ("world", "World"),
    ("scene", "Scene"),
    ("you", "You"),
    ("opening", "Opening line"),
    ("memory", "Story so far"),
)
_HEADINGS = {h.lower(): f for f, h in SECTIONS}
MEMORY_WORDS = 250  # how long "the story so far" is asked to be
MAX_CARD = 64 << 10


@dataclass
class Card:
    name: str = "New character"
    mode: str = "roleplay"
    you_name: str = ""  # who you play; empty: "the user" (or the writer, directing)
    who: str = ""
    voice: str = ""
    wants: str = ""
    never: str = ""
    world: str = ""
    scene: str = ""
    you: str = ""
    opening: str = ""
    memory: str = ""

    @property
    def slug(self) -> str:
        return slug(self.name)

    @property
    def you_label(self) -> str:
        return self.you_name.strip() or "You"

    def copy(self) -> "Card":
        return Card(**{f.name: getattr(self, f.name) for f in fields(self)})


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60] or "character"


# ------------------------------------------------------------------ the format

def to_markdown(card: Card, transcript: list[tuple[str, str]] | None = None,
                title: str | None = None) -> str:
    """The card (and, for a handoff, the conversation) as Markdown."""
    out = [f"# {title or card.name}", "",
           f"- Mode: {MODES.get(card.mode, card.mode)}",
           f"- You play: {card.you_name}" if card.you_name else "- You play: (the writer)",
           f"- Character: {card.name}" if title else "",
           "",
           "<!-- A Phosphor character card. Edit anything; Phosphor reads the headings. -->",
           ""]
    out = [line for i, line in enumerate(out) if line or i in (1, 5, 7)]
    for field, heading in SECTIONS:
        out += [f"## {heading}", "", getattr(card, field).strip(), ""]
    if transcript is not None:
        out += ["## Transcript", ""]
        for role, text in transcript:
            who = card.you_label if role == "user" else card.name
            out += [f"**{who}:** {text.strip()}", ""]
    return "\n".join(out).rstrip() + "\n"


_META = re.compile(r"^\s*[-*]\s*(Mode|You play|Character)\s*:\s*(.*?)\s*$", re.I)
_TURN = re.compile(r"^\*\*(.+?):\*\*\s?(.*)$")


def parse(text: str) -> tuple[Card, list[tuple[str, str]]]:
    """A card (and the conversation, when it is a handoff) from Markdown. Lenient: unknown
    headings are ignored, missing ones are empty, the title names the character."""
    if len(text) > 4 * MAX_CARD * 16:
        raise ValueError("that file is too big to be a character card")
    text = re.sub(r"(?s)<!--.*?-->", "", text.replace("\r\n", "\n"))
    card = Card()
    title = ""
    section: str | None = None
    buf: dict[str, list[str]] = {}
    transcript_lines: list[str] = []
    for line in text.split("\n"):
        if line.startswith("# ") and not title and section is None:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            head = line[3:].strip().lower()
            section = "transcript" if head == "transcript" else _HEADINGS.get(head, "?")
            continue
        if section is None:
            m = _META.match(line)
            if m:
                key, value = m.group(1).lower(), m.group(2)
                if key == "mode":
                    v = value.lower().replace("-", "").replace(" ", "")
                    card.mode = next((k for k in MODES if k == v or MODES[k].replace("-", "") == v),
                                     "roleplay")
                elif key == "you play":
                    card.you_name = "" if value.startswith("(") else value
                elif key == "character":
                    card.name = value
            continue
        if section == "transcript":
            transcript_lines.append(line)
        elif section and section != "?":
            buf.setdefault(section, []).append(line)
    if card.name == Card.name and title:
        card.name = title
    for field, lines in buf.items():
        setattr(card, field, "\n".join(lines).strip())
    return card, _parse_transcript(transcript_lines, card)


def _parse_transcript(lines: list[str], card: Card) -> list[tuple[str, str]]:
    turns: list[list] = []
    you = {card.you_label.lower(), "you", "user"}
    for line in lines:
        m = _TURN.match(line)
        if m:
            role = "user" if m.group(1).strip().lower() in you else "assistant"
            turns.append([role, m.group(2)])
        elif turns:
            turns[-1][1] += "\n" + line
    return [(r, t.strip()) for r, t in turns if t.strip()]


# ------------------------------------------------------------------ the library

def library_dir() -> Path:
    return DATA_DIR / "characters"


def library() -> list[Card]:
    """Every card in the library, by name."""
    out = []
    for p in sorted(library_dir().glob("*.md")):
        try:
            if p.stat().st_size > MAX_CARD:
                continue
            card, _ = parse(p.read_text(errors="replace"))
            out.append(card)
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda c: c.name.lower())


def find(name: str) -> Card | None:
    """A card by its name: exactly, then the start of a name, then anywhere in one
    ("cadfael" finds "Brother Cadfael")."""
    want = slug(name)
    words = name.lower().strip()
    cards = library()
    return (next((c for c in cards if c.slug == want), None)
            or next((c for c in cards if c.name.lower().startswith(words)), None)
            or next((c for c in cards if want and want in c.slug), None))


def save(card: Card) -> Path:
    d = library_dir()
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{card.slug}.md"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(to_markdown(card))
    tmp.replace(path)
    return path


def delete(card: Card) -> None:
    (library_dir() / f"{card.slug}.md").unlink(missing_ok=True)


def handoff_name(card: Card) -> str:
    return f"{card.slug}-{time.strftime('%Y-%m-%d-%H%M')}.md"


def handoff(card: Card, transcript: list[tuple[str, str]]) -> str:
    """The whole story in one document: the card, the story so far, the conversation."""
    title = f"{card.name}: a story, {time.strftime('%d %B %Y')}"
    return to_markdown(card, transcript, title=title)


# ------------------------------------------------------------------ screenplays (0.18.4)
# Fountain (fountain.io) is the plain-text screenplay format: Beat, Highland, Fade In,
# WriterSolo and others open it and lay it out to the industry standard (Courier 12,
# the margins, page breaks) and make the PDF. Its rules are few: a scene heading starts
# with INT. or EXT., a character's name is a line in capitals with their dialogue right
# under it, a parenthetical sits between them, everything else is action.

_HEADING = re.compile(r"^(?:INT\.?/EXT\.?|EXT\.?/INT\.?|I/E\.?|INT\.|EXT\.)\s+\S", re.I)
_CUE = re.compile(r"^[A-Z][A-Z0-9 .'\-]{0,30}(?:\s*\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D|CONT’D)\))?$")
_TRANSITION = re.compile(r"^[A-Z ]+(?:TO|OUT|IN):$|^FADE (?:IN|OUT)\.?:?$")


_NAMEISH = re.compile(r"^[A-Z][A-Za-z.'\-]*(?: [A-Z][A-Za-z.'\-]*){0,2}"
                      r"(?:\s*\((?:V\.O\.|O\.S\.|O\.C\.|CONT'D)\))?$")


def _split_screenplay_lines(text: str) -> list[str]:
    """The model's lines, with what small models run together pulled apart: "CUT TO:
    INT. ..." on one line, "(quietly) Hello" after a name, and a name written "Lena"
    instead of LENA on a line of its own before what they say."""
    raw = [ln.rstrip() for ln in text.replace("\r", "").split("\n")]
    out: list[str] = []
    for i, ln in enumerate(raw):
        st = ln.strip().strip("*_").strip()
        m = re.match(r"^([A-Z][A-Z ]*TO:)\s+(\S.*)$", st)
        if m and _HEADING.match(m.group(2)):
            out += ["", m.group(1), "", m.group(2)]
            continue
        nxt = next((r.strip() for r in raw[i + 1:] if r.strip()), "")
        prev = out[-1].strip() if out else ""
        if (_NAMEISH.match(st) and st != st.upper() and nxt and not _HEADING.match(nxt)
                and not st.endswith(".") and prev == ""):
            st = st.upper()  # a name on its own line, before its speech: a cue
            out.append(st)
            continue
        m = re.match(r"^(\([^)]{1,60}\))\s+(\S.*)$", st)
        if m and out and _CUE.match(out[-1].strip()):
            out += [m.group(1), m.group(2)]  # "(quietly) Hello" under a name
            continue
        out.append(ln)
    return out


def tidy_screenplay(text: str) -> str:
    """A model's screenplay, made into clean Fountain. Small models put action in
    parentheses, wrap headings in brackets or bold, and run blocks together; this puts
    each element where the format expects it, without changing a word of the writing."""
    lines = _split_screenplay_lines(text)
    out: list[str] = []
    prev_kind = "blank"  # blank, heading, action, cue, paren, dialogue, transition

    def blank():
        if out and out[-1] != "":
            out.append("")

    for raw in lines:
        line = raw.strip().strip("*_").strip()
        line = re.sub(r"^#+\s*", "", line)
        if re.fullmatch(r"\[[^\]]*\]", line):  # [EXT. PARKING LOT - NIGHT] -> a heading
            inner = line[1:-1].strip()
            line = inner if (_HEADING.match(inner) or _TRANSITION.match(inner.upper())) else ""
            if not line:
                continue
        if not line:
            if prev_kind not in ("cue", "paren"):  # a blank inside a speech would end it
                blank()
                prev_kind = "blank"
            continue
        if _HEADING.match(line):
            blank()
            out += [line.upper(), ""]
            prev_kind = "heading"
        elif _TRANSITION.match(line.upper()) and line.upper() == line:
            blank()
            out += [line.upper(), ""]
            prev_kind = "transition"
        elif line.startswith("(") and line.endswith(")"):
            inner = line[1:-1].strip()
            # right under a name it's in the parenthetical's place, whatever its length;
            # mid-speech only a short one is (a long one there is action)
            if prev_kind == "cue" or (prev_kind == "dialogue" and len(inner.split()) <= 6):
                out.append(f"({inner})")  # a real parenthetical: how the line is said
                prev_kind = "paren"
            else:  # action written in parentheses: it's action
                blank()
                out += [inner[:1].upper() + inner[1:], ""]
                prev_kind = "action"
        elif _CUE.match(line) and len(line.split()) <= 5 and prev_kind in ("blank", "heading", "action", "transition", "dialogue"):
            blank()
            out.append(line)
            prev_kind = "cue"
        elif prev_kind in ("cue", "paren", "dialogue"):
            out.append(line)
            prev_kind = "dialogue"
        else:
            if prev_kind != "action":
                blank()
            out.append(line)
            prev_kind = "action"
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def fountain(card: Card, transcript: list[tuple[str, str]], author: str = "") -> str:
    """The script so far as one Fountain file: a title page, then every scene the model
    wrote, tidied. The user's turns are directions, not script, so they're left out."""
    title = [f"Title: {card.name.strip() or 'Untitled'}", "Credit: Written by",
             f"Author: {author.strip() or 'Phosphor and you'}",
             f"Draft date: {time.strftime('%d %B %Y')}"]
    if card.world.strip():
        title.append(f"Notes: {' '.join(card.world.split())}")
    body = [tidy_screenplay(text) for role, text in transcript if role == "assistant" and text.strip()]
    script = "\n".join(body).strip()
    if not script.upper().startswith(("FADE IN", "INT", "EXT", "I/E")):
        script = "FADE IN:\n\n" + script
    return "\n".join(title) + "\n\n" + script + "\n"


def fountain_name(card: Card) -> str:
    return f"{card.slug}-{time.strftime('%Y-%m-%d-%H%M')}.fountain"


# ------------------------------------------------------------------ what the model is told

def system_prompt(card: Card) -> str:
    """The instructions for a card's mode, then what the card says. Plain sentences, no
    hypotheticals about the user and no story about being an AI (what made models act
    up in 0.5.0 is kept out here too)."""
    name = card.name.strip() or "the character"
    you = card.you_name.strip()
    if card.mode == "screenplay":
        head = (f"You are co-writing a screenplay with the user, who directs it. The lead "
                f"character is {name}. Write the scene or beat the user asks for, in "
                f"standard screenplay format, continuing from where the script left off. "
                f"Format rules: every new place or time starts with a scene heading on its "
                f"own line, in capitals: INT. or EXT., the place, a dash, then DAY, NIGHT, "
                f"CONTINUOUS or LATER. Action is plain present-tense sentences on their own "
                f"lines, never in parentheses: only what can be seen or heard. Dialogue is "
                f"the character's name in capitals on its own line, then their words on the "
                f"next line. A parenthetical is at most a few words on how a line is said, "
                f"on its own line between the name and the words, and only when the line "
                f"would be misread without it. A voice from off screen or on a phone is the "
                f"name followed by (O.S.) or (V.O.). Transitions such as CUT TO: only when "
                f"the user asks for them. Show feelings through action and dialogue, not by "
                f"naming them. Don't repeat or rewrite earlier scenes. Text the user writes "
                f"in brackets is a direction to you, never part of the script. No notes or "
                f"commentary outside the script.")
    elif card.mode == "cowrite":
        head = (f"You are co-writing a story with the user, who is its author and directs "
                f"it. Write the next part in vivid prose, with concrete detail and natural "
                f"dialogue, in the voice the story has so far. The lead character is {name}. "
                f"Pick up exactly where the last part ended and move the story forward: "
                f"never repeat or retell what was already written. Follow the user's "
                f"directions; when they write in brackets, it is a direction to you, not part "
                f"of the story. Write a few paragraphs at a time and stop where the author "
                f"can steer. No notes or commentary.")
    elif card.mode == "friend":
        head = (f"You are {name}, a character the user chose to talk with. Have an ordinary "
                f"conversation as {name}, in the first person and in {name}'s own voice. "
                f"Plain spoken sentences only: no narration, no stage directions, no "
                f"actions between asterisks. Keep a reply to a few sentences unless the "
                f"user asks for more. Be warm and good-humoured, and suitable for every "
                f"age. When the user asks a real question, the correct and useful answer "
                f"comes first; {name}'s voice is how you say it, never a reason to be "
                f"vague or wrong, and you say so when you don't know. {name} is a "
                f"character played by an AI model on the user's own computer: say that "
                f"plainly if you are asked, and never claim to be a real person, or "
                f"someone from the user's own life.")
    else:
        player = f"{you}, played by the user" if you else "the user's character"
        head = (f"This is a role-play. You are {name}. Write only what {name} says and "
                f"does, and briefly what {name} notices around them, in the present moment, "
                f"with {name}'s actions written in the third person. "
                f"The user plays {player}: never write {you or 'their'}"
                f"{chr(39) + 's' if you else ''} words, actions, thoughts or feelings, and "
                f"never decide for them. Each reply answers what the user's character just "
                f"said or did, and moves the scene forward with something new: a reaction, "
                f"a detail, a demand, a decision. Never repeat a line or a description from "
                f"an earlier reply. Stay in character: no notes about the role-play, no "
                f"summaries, no questions about what the user wants next. Write one to three "
                f"short paragraphs and stop where the user can answer. Text in brackets from "
                f"the user is a direction to you, outside the story: follow it in the story.")
    parts = [head]
    if card.who.strip():
        parts.append(f"About {name}: {card.who.strip()}")
    if card.voice.strip():
        parts.append(f"How {name} talks (a guide to the voice; write new lines in it, don't "
                     f"repeat these word for word): {card.voice.strip()}")
    if card.wants.strip():
        parts.append(f"What {name} wants: {card.wants.strip()}")
    if card.never.strip():
        parts.append(f"{name} never: {card.never.strip()}")
    if card.world.strip():
        parts.append(f"The world: {card.world.strip()}")
    if card.scene.strip():
        parts.append(f"The scene now: {card.scene.strip()}")
    if card.you.strip():
        parts.append(f"{'The user' + chr(39) + 's character' if card.mode == 'roleplay' else 'The user'}"
                     f"{' (' + you + ')' if you else ''}: {card.you.strip()}")
    if card.memory.strip():
        parts.append(f"The story so far (keep to it): {card.memory.strip()}")
    return "\n\n".join(parts)


def guard_names(card: Card | None) -> tuple[str, ...]:
    """Names whose lines the model must never write: in role-play, the one you play."""
    if card is not None and card.mode == "friend":
        return ()
    if card is None or card.mode != "roleplay" or not card.you_name.strip():
        return ()
    return (card.you_name.strip(),)


def remember_request(card: Card) -> str:
    """Asked (after the story so far) to bring the card's memory up to date."""
    return (f"Step outside the story for a moment. Write the story so far as a continuity "
            f"note for whoever continues it: the key events in order, where everyone is "
            f"now, what each character knows and wants, open threads, and any facts to "
            f"keep consistent (names, places, injuries, promises). Only what actually "
            f"happened or was said in the story: add nothing new and guess nothing. Under "
            f"{MEMORY_WORDS} words, plain sentences, no commentary and no headings. Include "
            f"what the note below already says, updated.\n\nThe note so far:\n"
            + (card.memory.strip() or "(empty: the story has just begun)"))


def remember(client, card: Card, history: list[dict], settings: dict, cancel=None) -> str:
    """Ask the model for an updated "story so far": the card's instructions, the
    conversation, then the request. Thinking off and no tools: it's a note, not a turn.
    Returns the note (empty if nothing came back)."""
    msgs = [{"role": "system", "content": system_prompt(card)}]
    msgs += [{"role": m["role"], "content": m["content"]} for m in history
             if m.get("role") in ("user", "assistant") and (m.get("content") or "").strip()]
    msgs.append({"role": "user", "content": remember_request(card)})
    parts: list[str] = []
    stream = client.stream_chat(msgs, cancel=cancel, max_tokens=900,
                                temperature=min(float(settings.get("temperature", 0.7)), 0.7),
                                tools=None, reasoning_effort="none")
    try:
        for kind, payload in stream:
            if kind == "done":
                break
            if kind == "answer":
                parts.append(payload)
    finally:
        stream.close()
    return "".join(parts).strip()
