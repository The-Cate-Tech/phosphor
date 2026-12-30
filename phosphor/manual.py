# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The manual (0.18.14): what Phosphor is and how each part works, in one place.

The text is phosphor/manual.md: numbered sections (##), each a set of questions (###) with
their answers. Four parts are filled in from the code itself so they can't fall behind it:
the command list (/help's), the glossary (/explain's), the quantization table and the
fine-tune names (/decode's).

It is read three ways:
- CH7 MANUAL shows it whole, with its contents at the top; /manual TOPIC jumps there.
- The Simple view's ⚙ → Manual opens it in a window.
- The model: when a question is about Phosphor, the passages that answer it go with the
  question (find(), for_question()), so the model answers from the manual instead of
  guessing at buttons and commands. Nothing here reaches the network.
"""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

SOURCE = Path(__file__).with_name("manual.md")
# Since 0.20.0: every Phosphor app can install its own guide here, in the manual's layout
# (## a section, ### a question, an answer that stands alone). CH7 shows the guides of the
# apps on this PC after Phosphor's own sections, and the model gets their passages too.
GUIDES_DIR = Path("/usr/share/phosphor/guides")
MAX_GUIDE = 128 << 10
MAX_GUIDES = 48
APPS_SECTION = "22."  # "The other Phosphor apps": one line each, installed or not


@dataclass
class Entry:
    """One question and its answer, inside a numbered section."""
    section: str  # "6. Models: what the words mean"
    question: str  # "What is quantization (Q4_K_M, Q8_0…)?" ('' for a section's own text)
    body: str
    source: str = ""  # the app whose guide this is from ('' for Phosphor's own manual)

    @property
    def number(self) -> str:
        return self.section.split(".", 1)[0]

    def text(self) -> str:
        head = f"{self.section} › {self.question}" if self.question else self.section
        if self.source:
            head = f"[from the guide of {self.source}] {head}"
        return f"{head}\n{self.body}".strip()


# ---------------------------------------------------------------- the generated parts
def _commands() -> str:
    from .ui.commands import HELP
    lines = HELP.splitlines()[1:]  # without its own heading
    return "```\n" + "\n".join(lines) + "\n```"


def _glossary() -> str:
    from .learn import GLOSSARY
    return "\n\n".join(f"### {title}\n{text}" for title, text in GLOSSARY.values())


def _quants() -> str:
    from .learn import QUANTS
    rows = sorted(QUANTS.items(), key=lambda kv: kv[1][0])
    return "\n".join(f"- **{name}** (about {bits:g} bits a weight): {note}"
                     for name, (bits, note) in rows)


def _tunes() -> str:
    from .learn import TUNES
    # the words as they appear in names, for the patterns /decode looks for
    shown = {"abliterat": "Abliterated", "uncensor": "Uncensored", "thinking|reason": "Thinking, Reasoning",
             "coder|code(?![a-z])": "Coder", "(?<![a-z])vl(?![a-z])|vision": "VL, Vision",
             "instruct|(?<![a-z])it(?![a-z])|chat": "Instruct, it, Chat",
             "(?<![a-z])base(?![a-z])": "Base",
             "(?<![a-z])r1(?![0-9])|distill": "R1, Distill"}
    out = []
    for pattern, meaning in TUNES:
        word = shown.get(pattern) or pattern.capitalize()
        head, sep, rest = meaning.partition(": ")
        if sep and head.lower().startswith(word.split(",")[0].lower()[:5]):
            meaning = rest  # "Dolphin: an uncensored…" under the heading Dolphin
        if meaning.lower() == word.lower():
            meaning = "fine-tuned not to refuse"
        out.append(f"- **{word}**: {meaning}")
    return "\n".join(out)


FILL = {"commands": _commands, "glossary": _glossary, "quants": _quants, "tunes": _tunes}


@lru_cache(maxsize=1)
def text() -> str:
    """The whole manual as Markdown, the generated parts filled in."""
    raw = SOURCE.read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: FILL[m.group(1)](), raw)


@lru_cache(maxsize=1)
def entries() -> list[Entry]:
    """Phosphor's own manual, as questions and answers."""
    return _parse(text())


def _parse(markdown: str, source: str = "") -> list[Entry]:
    out: list[Entry] = []
    section, question, body = "", "", []

    def close() -> None:
        b = "\n".join(body).strip()
        if section and (b or question):
            out.append(Entry(section, question, b, source))

    fence = False
    for line in markdown.splitlines():
        if line.startswith("```"):
            fence = not fence
        if not fence and line.startswith("## "):
            close()
            section, question, body = line[3:].strip(), "", []
        elif not fence and line.startswith("### "):
            close()
            question, body = line[4:].strip(), []
        elif not fence and line.startswith("# "):
            continue
        else:
            body.append(line)
    close()
    return out


def sections() -> list[str]:
    seen: list[str] = []
    for e in entries():
        if e.section not in seen:
            seen.append(e.section)
    return seen


# ---------------------------------------------------------------- the other apps' guides
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_CONTROL = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _guide_files() -> tuple:
    """(path, changed, size) of every guide a package installed, in name order. Read on
    every use, so a guide is as new as its app: a list of a small folder costs nothing."""
    from . import apps
    try:
        paths = sorted(p for p in GUIDES_DIR.iterdir() if p.suffix == ".md")
    except OSError:
        return ()
    out = []
    for path in paths[:MAX_GUIDES]:
        ok, _why = apps.trusted(path)  # root's files only: these texts reach the model
        if not ok:
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        if 0 < st.st_size <= MAX_GUIDE:
            out.append((str(path), st.st_mtime_ns, st.st_size))
    return tuple(out)


@lru_cache(maxsize=2)
def _guides(files: tuple) -> tuple:
    """((app name, markdown), ...) for these files."""
    out = []
    for path, _changed, _size in files:
        try:
            raw = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        raw = _CONTROL.sub("", _COMMENT.sub("", raw))
        title = next((ln[2:].strip() for ln in raw.splitlines() if ln.startswith("# ")), "")
        name = title or Path(path).stem.replace("-", " ").title()
        out.append((name[:60], raw))
    return tuple(out)


def guides() -> list[tuple[str, str]]:
    """The guides of the Phosphor apps installed on this PC: (app name, markdown)."""
    return list(_guides(_guide_files()))


@lru_cache(maxsize=2)
def _guide_entries(files: tuple) -> tuple:
    out: list[Entry] = []
    for name, markdown in _guides(files):
        out += _parse(markdown, name)
    return tuple(out)


def guide_entries() -> list[Entry]:
    return list(_guide_entries(_guide_files()))


def all_entries() -> list[Entry]:
    return entries() + guide_entries()


def full_text() -> str:
    """The manual and, after it, the guide of every Phosphor app on this PC."""
    found = guides()
    if not found:
        return text()
    return text().rstrip() + "\n\n" + "\n\n".join(md.strip() for _n, md in found) + "\n"


def guide_sections() -> list[tuple[str, str]]:
    """(app name, section) of the installed guides, in order."""
    seen: list[tuple[str, str]] = []
    for e in guide_entries():
        if (e.source, e.section) not in seen:
            seen.append((e.source, e.section))
    return seen


# ---------------------------------------------------------------- finding passages
_WORD = re.compile(r"/?[a-z0-9][a-z0-9_+.-]*")
_STOP = set("""a an and are as at be but by can do does doing for from get got has have how
i if in into is it its me my no not of on or so that the their them then there these this
to too up us was we what when where which who why will with would you your yours i'm i've
it's don't what's let should could tell want need""".split())


def _words(s: str) -> list[str]:
    out = []
    for w in _WORD.findall(s.lower()):
        w = w.strip(".-+")
        if not w or w in _STOP:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]  # models -> model
        out.append(w)
    return out


def _index():
    return _index_of(_guide_files())


@lru_cache(maxsize=2)
def _index_of(files: tuple):
    import math
    docs = []
    for e in entries() + list(_guide_entries(files)):
        title = _words(e.section + " " + e.question)
        body = _words(e.body)
        docs.append((e, title, body))
    df: dict[str, int] = {}
    for _e, title, body in docs:
        for w in set(title) | set(body):
            df[w] = df.get(w, 0) + 1
    n = len(docs)
    idf = {w: math.log(1 + n / c) for w, c in df.items()}
    return docs, idf


# sections the model gets only when asked for them by name: long lists that would crowd out
# the answer to an ordinary question
_LISTS = ("18.", "19.", "20.", "21.")


def _about_apps(e: Entry) -> bool:
    return bool(e.source) or e.section.startswith(APPS_SECTION)


def find(query: str, n: int = 3, apps_only: bool = False) -> list[Entry]:
    """The entries that best answer `query`, best first. `apps_only`: look only in the
    other apps' guides and the list of apps."""
    # "phosphor" is on every page: it says the question is about the app, not which part
    words = [w for w in _words(query) if w != "phosphor"]
    named = "phosphor" in _words(query)  # …but a tie goes to the entry about the app itself
    if named and not words:  # "what is phosphor?": the entries about it, in order
        return [e for e in entries() if "phosphor" in _words(e.question)
                and not e.section.startswith(APPS_SECTION)][:n]
    if not words:
        return []
    docs, idf = _index()
    scored = []
    for e, title, body in docs:
        if apps_only and not _about_apps(e):
            continue
        score = 0.0
        for w in set(words):
            if w not in idf:
                continue
            tf = body.count(w)
            score += idf[w] * (3 * min(title.count(w), 1) + min(tf, 4))
            if w.startswith("/") and w in body:
                # a command named in the question: most of all where it's what the entry
                # is about (named in its question, or at the start of its answer)
                early = w in _words(e.body[:160])
                score += idf[w] * (12 if w in title else 6 if early else 2)
        if named and score and "phosphor" in title:
            score *= 1.6
        if e.section.startswith(_LISTS):
            score *= 0.5
        if score > 0:
            scored.append((score, e))
    scored.sort(key=lambda se: -se[0])
    return [e for _s, e in scored[:n]]


def passages(query: str, limit: int = 2400, n: int = 3, apps_only: bool = False) -> str:
    """The best entries for `query` as one block of text, at most `limit` characters."""
    out, used = [], 0
    for e in find(query, n, apps_only):
        t = e.text()
        if used and used + len(t) > limit:
            break
        out.append(t[:limit])
        used += len(t) + 2
    return "\n\n".join(out)


# ---------------------------------------------------------------- is it about Phosphor?
_BUTTONS = ("HUSH", "FORGET", "SIMPLE VIEW", "PICK FOR ME", "GET STARTER", "STATS IMAGE",
            "BUG REPORT", "BARGE-IN", "UNLOAD", "RELOAD", "PICTURES / VIDEO", "TOOLS:",
            "LOOK:", "SHELL", "BENCH", "ENGINE", "SPEAK", "THINK:")
_APP = re.compile(r"\b(this|the|your) (app|application|program|software|panel|window|"
                  r"screen|interface|gui)\b", re.I)
_CHANNEL = re.compile(r"\bch ?[1-7]\b|\bchannel ?[1-7]\b", re.I)
# things only this app has, asked about in ordinary words
_PHRASES = re.compile(r"\b(push[- ]to[- ]talk|scroll ?back|full panel|simple view|models? "
                      r"folder|the mic\b|\bF9\b|status bar|bezel|task (row|buttons?)|"
                      r"character cards?|stats image)", re.I)
_ASKING = re.compile(r"\b(how|where|what|why|which|can|does|do|is|explain|help)\b", re.I)


@lru_cache(maxsize=1)
def _commands_known() -> frozenset:
    from .ui.commands import COMMANDS
    return frozenset(c.lower() for c in COMMANDS) | {"/manual"}


def about_phosphor(question: str) -> bool:
    """Does this look like a question about Phosphor itself? Errs toward no: a manual
    excerpt beside an unrelated question costs room in the model's context."""
    q = question.strip()
    if not q or len(q) > 2000:
        return False
    if re.search(r"\bphosphor\b", q, re.I):
        return True
    if any(w in _commands_known() for w in re.findall(r"(?<![\w/])/[a-z]+", q.lower())):
        return True
    if _CHANNEL.search(q) or any(b in q for b in _BUTTONS):
        return True
    if _PHRASES.search(q) and _ASKING.search(q):
        return True
    return bool(_APP.search(q) and _ASKING.search(q))


def about_an_app(question: str) -> bool:
    """Does this look like a how-to question that one of the Phosphor apps answers, though
    it names neither Phosphor nor the app ("how do I scan a document?")? Only the apps'
    guides and the list of apps are looked at, and most of the question's own words have
    to be found in one entry: an excerpt beside an unrelated question costs room. It
    matches words, not meanings: "photos off my phone" doesn't find "files from my
    phone"."""
    q = question.strip()
    if not q or len(q) > 400 or not _ASKING.search(q):
        return False
    words = set(_words(q))
    if not 2 <= len(words) <= 14:
        return False
    docs, idf = _index()
    top = max(idf.values(), default=1.0)
    total = sum(idf.get(w, top) for w in words)
    for e, title, body in docs:
        if not _about_apps(e):
            continue
        in_title = words & set(title)
        hit = in_title | (words & set(body))
        # a guide's question names what it's about; an app's one line in the list of apps
        # is all there is, so there the words may all be in the line
        if ((in_title or not e.source) and len(hit) >= 2
                and sum(idf[w] for w in hit) >= 0.6 * total):
            return True
    return False


INTRO = ("Reference for this question: it seems to be about Phosphor, the app this "
         "conversation runs in. Below are the parts of Phosphor's manual that best match it. "
         "If the question is about Phosphor, answer from them in your own words, name the "
         "buttons and commands exactly as written there, and say so when they don't cover "
         "it instead of guessing. If the question isn't about Phosphor, ignore them.")


INTRO_APPS = ("Reference for this question: the user's PC has a set of apps called Phosphor, "
              "and one of them may do what is asked. Below is what Phosphor's manual says "
              "about the ones that match. If one fits, say which app does it and answer "
              "from the passage, with buttons and commands exactly as written there; an app "
              "the passage only lists by name may still need installing. Answer the "
              "question in general as well if that helps. If none fits, ignore them.")


def for_question(question: str, limit: int = 2400) -> str:
    """What to add to the instructions for this one question, or '' when it isn't about
    Phosphor (or nothing in the manual matches)."""
    named = about_phosphor(question)
    if not (named or about_an_app(question)):
        return ""
    found = passages(question, limit=limit, n=3 if named else 2, apps_only=not named)
    if not found:
        return ""
    if not named:
        return f"{INTRO_APPS}\n<phosphor_manual>\n{found}\n</phosphor_manual>"
    intro = INTRO
    if "[from the guide of " in found:
        intro += (" A passage marked as from the guide of another Phosphor app is about "
                  "that app, which is installed on this PC: name the app when you answer "
                  "from it.")
    return f"{intro}\n<phosphor_manual>\n{found}\n</phosphor_manual>"


def with_manual(system: str, question: str, enabled: bool = True) -> str:
    """The system prompt for this question: as it was, plus the manual's passages when the
    question is about Phosphor."""
    extra = for_question(question) if enabled else ""
    if not extra:
        return system
    return f"{system}\n\n{extra}" if system else extra


# ---------------------------------------------------------------- CH7
def topic_line(query: str) -> int | None:
    """The line of render()'s text where the best entry for `query` starts (for /manual
    TOPIC), or None. A section's number ('6') or name jumps to the section."""
    q = query.strip().lower()
    if not q:
        return None
    target = None
    for s in sections():  # a section's number, or its whole title
        if q.rstrip(".") == s.split(".", 1)[0] or q == s.lower() \
                or q == s.lower().split(". ", 1)[-1]:
            target = ("section", s)
            break
    if target is None:  # an app's name: the start of its guide
        short = q.removeprefix("phosphor").strip()
        for app, section in guide_sections():
            if short and short == app.lower().removeprefix("phosphor").strip():
                target = ("section", section)
                break
    if target is None:
        best = find(query, 1)
        if not best:
            return None
        e = best[0]
        target = ("question", e.question) if e.question else ("section", e.section)
    return _anchors().get(target)


_ANCHOR_CACHE: dict = {}


def _anchors() -> dict:
    return _ANCHOR_CACHE.get("last", {})


def render(cols: int, rows: int = 0) -> str:
    """CH7: the manual as ANSI text at the screen's width, contents first."""
    from .ui.screens import D, G, H, RESET, V
    width = max(30, cols - 1)
    lines: list[str] = []
    anchors: dict = {}

    def wrap(s: str, indent: str = "", sub: str = "") -> None:
        for ln in textwrap.wrap(s, width, initial_indent=indent,
                                subsequent_indent=sub or indent) or [""]:
            lines.append(ln)

    lines.append(f"{H}THE PHOSPHOR MANUAL{RESET}")
    wrap("Alt+7 or /manual. Scroll with the wheel, the bar on the right, PgUp/PgDn or "
         "Home/End. /manual TOPIC jumps to it (/manual models, /manual 6). Or just ask the "
         "model: questions about Phosphor are answered from this.", "", "")
    lines.append(f"{D}" + "─" * width + RESET)
    lines.append(f"{H}CONTENTS{RESET}")
    for s in sections():
        for ln in textwrap.wrap(s, width - 2, subsequent_indent="    ") or [""]:
            lines.append(f"  {V}{ln}{RESET}")
    extra = guide_sections()
    if extra:
        lines.append("")
        lines.append(f"{H}THE PHOSPHOR APPS ON THIS PC{RESET}")
        wrap("Each app brings its own guide. /manual and the app's name jumps to it "
             "(/manual share).", "  ", "  ")
        for _app, s in extra:
            for ln in textwrap.wrap(s, width - 2, subsequent_indent="    ") or [""]:
                lines.append(f"  {V}{ln}{RESET}")
    lines.append("")

    current = ""
    fence = False
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            joined = re.sub(r"[`*]", "", " ".join(p.strip() for p in paragraph))
            for ln in textwrap.wrap(joined, width):
                lines.append(V + ln + RESET)
            paragraph.clear()

    for raw in full_text().splitlines():
        if raw.startswith("```"):
            flush()
            fence = not fence
            continue
        if fence:  # kept as written, folded at the width (a longer line would wrap
            # on the screen and put every place below it off by one)
            body = "  " + raw
            while True:
                lines.append(f"{G}{body[:width]}{RESET}")
                body = "      " + body[width:]
                if len(body) <= 6:
                    break
            continue
        if raw.startswith("# "):
            continue
        if raw.startswith("## "):
            flush()
            current = raw[3:].strip()
            lines.append("")
            lines.append(f"{D}" + "═" * width + RESET)
            anchors[("section", current)] = len(lines)
            lines.append(f"{H}{current.upper()}{RESET}")
            continue
        if raw.startswith("### "):
            flush()
            q = raw[4:].strip()
            lines.append("")
            anchors[("question", q)] = len(lines)
            wrap(q, "")
            for i in range(anchors[("question", q)], len(lines)):
                lines[i] = f"{G}{lines[i]}{RESET}"
            continue
        if raw.startswith("- "):
            flush()
            item = re.sub(r"[`*]", "", raw[2:])
            for i, ln in enumerate(textwrap.wrap(item, width - 4) or [""]):
                lines.append(V + ("  • " if i == 0 else "    ") + ln + RESET)
            continue
        if not raw.strip():
            flush()
            continue
        paragraph.append(raw)
    flush()
    _ANCHOR_CACHE["last"] = anchors
    return "\n".join(lines) + "\n"
