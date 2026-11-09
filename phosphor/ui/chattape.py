# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH2 of the CRT: the conversation laid out like a terminal session.

    > what does laudato si say about creation?        your words, amber
      · the user wants a summary of ...                the model thinking, dim
    $ vatican_documents "laudato si creation"          a lookup, as a shell command
      ↳ 5 results · Laudato si' (24 May 2015)          what came back
    Laudato si is Pope Francis's 2015 encyclical ...   the answer, typed out
      [35.5 tok/s · first word 3.0s]

The formatter word-wraps to the screen width and turns every event into ANSI
text; the typist drips that text into the pyte screen a few characters per
frame so it reads like a teletype. On a resize everything is laid out again.
"""

from __future__ import annotations

import re

# 24-bit SGR colours; in green/amber phosphor mode the CRT maps them to brightness
RESET = "\x1b[0m"
STYLE = {
    "user": "\x1b[1;38;2;255;184;74m",
    "user_text": "\x1b[38;2;255;216;154m",
    "thought": "\x1b[2;38;2;111;143;118m",
    "tool": "\x1b[38;2;127;216;255m",
    "result": "\x1b[2;38;2;159;200;180m",
    "answer": "\x1b[38;2;200;255;216m",
    "stats": "\x1b[2;38;2;120;140;125m",
    "note": "\x1b[2;38;2;150;160;150m",
    "error": "\x1b[38;2;255;110;95m",
    "help": "\x1b[38;2;170;235;190m",
    "title": "\x1b[1;38;2;255;184;74m",
    "command": "\x1b[38;2;127;216;255m",
}
_TOKENS = re.compile(r"\n|[ \t]+|[^\s]+")


class Formatter:
    """Turns conversation events into (ansi, visible_text) chunks, word-wrapped."""

    def __init__(self, cols: int, thought_cap: int = 600) -> None:
        self.cols = max(20, cols)
        self.thought_cap = thought_cap
        self.col = 0
        self.indent = 0
        self.section: str | None = None
        self._thought_chars = 0
        self._thought_cut = False

    # -- low level
    def _newline(self, out: list) -> None:
        out.append(("raw", "\r\n"))
        self.col = 0
        if self.indent:
            out.append(("text", " " * self.indent))
            self.col = self.indent

    def _ensure_line_start(self, out: list) -> None:
        if self.col > 0:
            self.indent = 0
            out.append(("raw", "\r\n"))
            self.col = 0

    def _flow(self, out: list, text: str) -> None:
        """Word-wrap `text` from the current column, honouring the hanging indent."""
        for tok in _TOKENS.findall(text):
            if tok == "\n":
                self._newline(out)
                continue
            if tok.isspace():
                if self.col > self.indent and self.col + len(tok) < self.cols:
                    out.append(("text", tok))
                    self.col += len(tok)
                continue
            while tok:
                room = self.cols - self.col
                if len(tok) <= room:
                    out.append(("text", tok))
                    self.col += len(tok)
                    tok = ""
                elif self.col > self.indent:
                    self._newline(out)
                else:  # longer than a whole line: hard break
                    out.append(("text", tok[:room]))
                    tok = tok[room:]
                    self._newline(out)

    def _block(self, style: str, first: str, text: str, indent: int) -> list:
        out: list = []
        self._ensure_line_start(out)
        out.append(("raw", STYLE[style]))
        out.append(("text", first))
        self.col = len(first)
        self.indent = indent
        self._flow(out, text)
        out.append(("raw", RESET))
        self.indent = 0
        out.append(("raw", "\r\n"))
        self.col = 0
        return out

    # -- events
    def user(self, text: str) -> list:
        out: list = []
        self._ensure_line_start(out)
        out.append(("raw", "\r\n"))
        out.append(("raw", STYLE["user"]))
        out.append(("text", "> "))
        out.append(("raw", RESET + STYLE["user_text"]))
        self.col = 2
        self.indent = 2
        self._flow(out, text)
        out.append(("raw", RESET))
        self.indent = 0
        out.append(("raw", "\r\n"))
        self.col = 0
        self.section = None
        self._thought_chars = 0
        self._thought_cut = False
        return out

    def thought(self, text: str) -> list:
        out: list = []
        if self._thought_cut:
            return out
        if self.thought_cap and self._thought_chars + len(text) > self.thought_cap:
            text = text[: max(0, self.thought_cap - self._thought_chars)] + " …"
            self._thought_cut = True
        self._thought_chars += len(text)
        if self.section != "thought":
            self._ensure_line_start(out)
            out.append(("raw", STYLE["thought"]))
            out.append(("text", "  · "))
            self.col = 4
            self.section = "thought"
        else:
            out.append(("raw", STYLE["thought"]))
        self.indent = 4
        self._flow(out, text)
        out.append(("raw", RESET))
        return out

    def answer(self, text: str) -> list:
        out: list = []
        if self.section != "answer":
            self._ensure_line_start(out)
            self.indent = 0
            self.section = "answer"
        out.append(("raw", STYLE["answer"]))
        self._flow(out, text)
        out.append(("raw", RESET))
        return out

    def tool_call(self, name: str, args: dict) -> list:
        detail = " ".join(f'"{v}"' for v in args.values()) if args else ""
        self.section = None
        return self._block("tool", "$ ", f"{name} {detail}".strip(), 2)

    def tool_result(self, summary: str, error: bool = False) -> list:
        self.section = None
        return self._block("error" if error else "result", "  ↳ ", summary, 4)

    def done(self, summary: str) -> list:
        self.section = None
        out: list = []
        self._ensure_line_start(out)
        if summary:
            out += self._block("stats", "  ", f"[{summary}]", 2)
        return out

    def note(self, text: str, error: bool = False) -> list:
        self.section = None
        return self._block("error" if error else "note", "// ", text, 3)

    def print(self, text: str, style: str = "help") -> list:
        """Lines exactly as given (tables stay lined up), cut to the screen width.

        A line starting with "## " is a heading; "$ " starts a command line. The
        "raw" style shows text untouched (for model output in /raw).
        """
        self.section = None
        out: list = []
        self._ensure_line_start(out)
        self.indent = 0
        raw = style == "raw"
        for line in text.split("\n"):
            kind = "result" if raw else style
            if raw and line.startswith(("=== ", "--- ")):
                kind = "title"
            elif not raw and line.startswith("## "):
                kind, line = "title", line[3:]
            elif not raw and line.lstrip().startswith("$ "):
                kind = "command"
            out.append(("raw", STYLE.get(kind, STYLE["help"])))
            while len(line) > self.cols:
                out.append(("text", line[: self.cols]))
                out.append(("raw", "\r\n"))
                line = line[self.cols:]
            if line:
                out.append(("text", line))
            out.append(("raw", RESET + "\r\n"))
        self.col = 0
        return out

    def picture(self, cells: list, caption: str = "") -> list:
        """A picture in half-block characters: each cell is ▀ with the top pixel as its
        colour and the bottom pixel as its background. Shrunk to fit the screen."""
        self.section = None
        out: list = []
        self._ensure_line_start(out)
        self.indent = 0
        if cells and cells[0]:
            w0, h0 = len(cells[0]), len(cells)
            w = min(w0, max(8, self.cols - 4))
            h = max(1, round(h0 * w / w0))
            for y in range(h):
                row = cells[min(h0 - 1, y * h0 // h)]
                out.append(("text", "  "))
                last = None
                for x in range(w):
                    top, bottom = row[min(w0 - 1, x * w0 // w)]
                    if (top, bottom) != last:
                        out.append(("raw", "\x1b[38;2;%d;%d;%d;48;2;%d;%d;%dm" % (*top, *bottom)))
                        last = (top, bottom)
                    out.append(("text", "▀"))
                out.append(("raw", RESET + "\r\n"))
        self.col = 0
        if caption:
            out += self._block("result", "  ↳ ", caption, 4)
        return out

    TOKEN_COLORS = ("\x1b[38;2;255;210;140m", "\x1b[38;2;90;170;115m")  # bright / dim

    def tokens(self, pieces: list) -> list:
        """Streamed pieces in alternating colours, so you can see where each one ends."""
        self.section = None
        out: list = []
        self._ensure_line_start(out)
        self.indent = 0
        self.col = 0
        for i, piece in enumerate(pieces):
            out.append(("raw", self.TOKEN_COLORS[i % 2]))
            parts = piece.split("\n")
            for j, seg in enumerate(parts):
                while seg:
                    room = self.cols - self.col
                    if room <= 0:
                        out.append(("raw", "\r\n"))
                        self.col, room = 0, self.cols
                    out.append(("text", seg[:room]))
                    self.col += len(seg[:room])
                    seg = seg[room:]
                if j < len(parts) - 1:  # a line break inside the piece
                    if self.col >= self.cols:
                        out.append(("raw", "\r\n"))
                        self.col = 0
                    out.append(("text", "⏎"))
                    out.append(("raw", "\r\n"))
                    self.col = 0
        out.append(("raw", RESET + "\r\n"))
        self.col = 0
        return out


class ChatTape:
    """Keeps the conversation, lays it out for a screen, and types it out."""

    def __init__(self, cols: int, thought_cap: int = 600, cps: int = 160) -> None:
        self.thought_cap = thought_cap
        self.cps = cps  # minimum characters per second of the teletype
        self.events: list[tuple[str, tuple]] = []
        self.fmt = Formatter(cols, thought_cap)
        self.pending: list[tuple[str, str]] = []
        self._hold: tuple[str | None, str] = (None, "")
        # notes and command output that arrive mid-answer wait for a break, so they
        # never split the answer (or a word) in two
        self._asides: list[tuple[str, tuple]] = []
        self._streaming = False
        self._quiet = 0.0

    STREAMED = ("answer", "thought")
    ASIDES = ("note", "print", "tokens", "picture")
    ASIDE_WAIT = 1.5  # seconds without new text before a waiting note is shown anyway

    def add(self, kind: str, *args) -> None:
        if kind in self.ASIDES and self._streaming:
            self._asides.append((kind, args))
            return
        if kind in self.STREAMED:
            self._streaming = True
            self._quiet = 0.0
        elif kind in ("user", "tool_call"):
            self._end_stream()  # whatever waited belongs before the new question or lookup
        self._add(kind, *args)
        if kind == "done":
            self._end_stream()

    def _end_stream(self) -> None:
        self._streaming = False
        if self._asides:
            self._flush_hold()
            waiting, self._asides = self._asides, []
            for kind, args in waiting:
                self._add(kind, *args)

    def _add(self, kind: str, *args) -> None:
        # streamed text arrives in token-sized pieces; merge it so a re-layout sees
        # whole sentences, and hold back a half-finished word so it never gets split
        if kind in self.STREAMED and self.events and self.events[-1][0] == kind:
            self.events[-1] = (kind, (self.events[-1][1][0] + args[0],))
        else:
            self.events.append((kind, args))
        if len(self.events) > 400:  # the side transcript keeps the full history
            self.events = self.events[-300:]
        if kind in self.STREAMED:
            hold_kind, hold = self._hold
            text = (hold if hold_kind == kind else "") + args[0]
            if hold_kind not in (None, kind):
                self._flush_hold()
            m = re.search(r"\S+$", text)
            if m:
                self._hold = (kind, m.group(0))
                text = text[: m.start()]
            else:
                self._hold = (None, "")
            if text:
                self.pending.extend(getattr(self.fmt, kind)(text))
            return
        self._flush_hold()
        self.pending.extend(getattr(self.fmt, kind)(*args))

    def _flush_hold(self) -> None:
        kind, text = self._hold
        self._hold = (None, "")
        if kind and text:
            self.pending.extend(getattr(self.fmt, kind)(text))

    def flush(self) -> None:
        self._flush_hold()

    def clear(self) -> None:
        """Forget what is on the screen (Ctrl+L); new events start a fresh page."""
        self.events = []
        self.pending = []
        self._hold = (None, "")
        self._asides = []
        self._streaming = False
        self.fmt = Formatter(self.fmt.cols, self.thought_cap)

    def relayout(self, cols: int) -> list[tuple[str, str]]:
        """Fresh layout of everything so far (used after a resize). Returns the chunks."""
        self.fmt = Formatter(cols, self.thought_cap)
        chunks: list = []
        for kind, args in self.events:
            chunks.extend(getattr(self.fmt, kind)(*args))
        self.pending = []
        self._hold = (None, "")
        return chunks

    def take(self, dt: float) -> str:
        """Text to feed the screen this frame: escape codes at once, visible text paced."""
        if self._asides:
            self._quiet += dt
            if self._quiet >= self.ASIDE_WAIT:  # the answer has stalled: show them now
                self._end_stream()
        budget = max(1, int(self.cps * dt))
        backlog = sum(len(t) for k, t in self.pending if k == "text")
        budget = max(budget, backlog // 20)  # catch up if the model outruns the teletype
        out = []
        while self.pending:
            kind, text = self.pending[0]
            if kind == "raw":
                out.append(text)
                self.pending.pop(0)
                continue
            if budget <= 0:
                break
            if len(text) <= budget:
                out.append(text)
                budget -= len(text)
                self.pending.pop(0)
            else:
                out.append(text[:budget])
                self.pending[0] = (kind, text[budget:])
                budget = 0
        return "".join(out)

    @property
    def busy(self) -> bool:
        return bool(self.pending or self._asides)


def render(chunks: list[tuple[str, str]]) -> str:
    return "".join(text for _, text in chunks)


def tail_text(chunks: list[tuple[str, str]], keep_lines: int) -> str:
    """The last `keep_lines` lines of a layout, starting in the right colour.

    After a resize only the bottom of a long conversation can be seen, so feeding
    the whole history into the screen again would be wasted work.
    """
    cut, count = 0, 0
    for i in range(len(chunks) - 1, -1, -1):
        kind, text = chunks[i]
        if kind == "raw" and text.endswith("\r\n"):
            count += 1
            if count > keep_lines:
                cut = i + 1
                break
    style = ""
    for kind, text in chunks[:cut]:
        if kind == "raw" and text.startswith("\x1b["):
            style = text.replace("\r\n", "")
    return (RESET + style if cut else "") + "".join(text for _, text in chunks[cut:])
