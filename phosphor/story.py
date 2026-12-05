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

Three modes, because they ask different things of a model:
  role-play    it plays the character, and never writes your lines or your actions
  co-write     prose; you are the author and direct it
  screenplay   standard screenplay format; you direct
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, fields
from pathlib import Path

from .config import DATA_DIR

MODES = {"roleplay": "role-play", "cowrite": "co-write", "screenplay": "screenplay"}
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


# ------------------------------------------------------------------ what the model is told

def system_prompt(card: Card) -> str:
    """The instructions for a card's mode, then what the card says. Plain sentences, no
    hypotheticals about the user and no story about being an AI (what made models act
    up in 0.5.0 is kept out here too)."""
    name = card.name.strip() or "the character"
    you = card.you_name.strip()
    if card.mode == "screenplay":
        head = (f"You are co-writing a screenplay with the user, who directs it. Write in "
                f"standard screenplay format: scene headings (INT. or EXT. PLACE - DAY or "
                f"NIGHT), action in present tense, each character's name in capitals on its "
                f"own line above their dialogue, parentheticals only when needed. The lead "
                f"character is {name}. Write the scene or the beat the user asks for; when "
                f"they write in brackets, it is a direction to you, not part of the script. "
                f"No notes or commentary outside the script.")
    elif card.mode == "cowrite":
        head = (f"You are co-writing a story with the user, who is its author and directs "
                f"it. Write the next part in vivid prose, with concrete detail and natural "
                f"dialogue, in the voice the story has so far. The lead character is {name}. "
                f"Follow the user's directions; when they write in brackets, it is a "
                f"direction to you, not part of the story. Write a few paragraphs at a time "
                f"and stop where the author can steer. No notes or commentary.")
    else:
        player = f"{you}, played by the user" if you else "the user's character"
        head = (f"This is a role-play. You are {name}. Write only what {name} says and "
                f"does, and briefly what {name} notices around them, in the present moment, "
                f"with {name}'s actions written in the third person. "
                f"The user plays {player}: never write {you or 'their'}"
                f"{chr(39) + 's' if you else ''} words, actions, thoughts or feelings, and "
                f"never decide for them. Stay in character: no notes about the role-play, no "
                f"summaries, no questions about what the user wants next. Write a few "
                f"paragraphs at most and stop where the user can answer. Text in brackets "
                f"from the user is a direction to you, outside the story.")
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
