# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Text helpers: split reasoning from answers, chunk into sentences, clean for speech."""

from __future__ import annotations

import re

_SENTENCE_END = re.compile(r"([.!?;:])(\s+)|(\n\s*\n)")


THINK_TAGS = {"<think>": "</think>", "<thinking>": "</thinking>",
              "<reasoning>": "</reasoning>", "[THINK]": "[/THINK]", "\u25c1think\u25b7": "\u25c1/think\u25b7"}
THINK_CLOSERS = tuple(THINK_TAGS.values())
# a tool call written out as text: the usual tags, and LFM2's
TOOL_TAGS = {"<tool_call>": "</tool_call>", "<|tool_call_start|>": "<|tool_call_end|>"}
TOOL_SEP = "\x1e"  # between one written-out tool call and the next


class TagSplitter:
    """Separates tagged regions in a token stream: thinking (<think>, <thinking>,
    <reasoning>, [THINK] ...) becomes 'thought', <tool_call>...</tool_call> and
    <|tool_call_start|>...<|tool_call_end|> (LFM2) become 'tool', everything else
    'answer'. Each tool region is followed by ('tool', TOOL_SEP), so two calls in a row
    can be told apart.

    Tags can arrive split across chunks ("<thi" + "nk>"), so a short tail is held
    back until it can be classified.

    Some models' chat templates open the thinking block for them, so their reply
    starts mid-thought and only the closing </think> shows up. With implicit=True
    the reply is held until it is clear: an explicit opening tag, a closing tag
    (everything before it was thinking), or the end (no thinking after all). In the
    normal mode an unexpected closing tag is reported as ('orphan_close', '').
    """

    HOLD_MAX = 16000  # characters held in implicit mode before giving up on a closer

    def __init__(self, implicit: bool = False) -> None:
        self.TAGS = {**{k: (v, "thought") for k, v in THINK_TAGS.items()},
                     **{k: (v, "tool") for k, v in TOOL_TAGS.items()}}
        self._close: str | None = None  # closing tag we are inside of
        self._kind = "answer"
        self._buf = ""
        self._implicit = implicit  # still undecided whether the reply began mid-thought
        self._strip_lead = False

    def _emit(self, out, text):
        if self._kind == "answer" and self._strip_lead:  # the blank line after </think>
            text = text.lstrip()
            if text:
                self._strip_lead = False
        if text:
            out.append((self._kind, text))

    def explicit(self) -> None:
        """The server sends thinking separately, so the content is never mid-thought."""
        self._implicit = False

    def _settle_implicit(self, out) -> bool:
        """Implicit mode: decide once there is enough text. True = keep holding."""
        head = self._buf.lstrip()
        if not head:
            return True
        if any(head.startswith(t) for t in THINK_TAGS):  # it opened the block itself
            self._implicit = False
            return False
        if any(t.startswith(head) for t in THINK_TAGS):  # could still become a tag
            return True
        hits = [(self._buf.find(c), c) for c in THINK_CLOSERS if c in self._buf]
        if hits:
            idx, closer = min(hits)
            self._kind = "thought"
            self._emit(out, self._buf[:idx])
            self._kind = "answer"
            self._buf = self._buf[idx + len(closer):]
            self._strip_lead = True
            self._implicit = False
            return False
        if len(self._buf) > self.HOLD_MAX:
            self._implicit = False
            return False
        return True

    def feed(self, text: str) -> list[tuple[str, str]]:
        self._buf += text
        out: list[tuple[str, str]] = []
        if self._implicit and self._settle_implicit(out):
            return out
        while True:
            if self._close:  # inside a tag: look for its end
                idx = self._buf.find(self._close)
                if idx >= 0:
                    self._emit(out, self._buf[:idx])
                    if self._kind == "tool":
                        out.append(("tool", TOOL_SEP))
                    self._buf = self._buf[idx + len(self._close):]
                    self._strip_lead = self._kind == "thought"
                    self._close, self._kind = None, "answer"
                    continue
                tags = [self._close]
            else:
                hits = [(self._buf.find(t), t) for t in self.TAGS if t in self._buf]
                orphans = [(self._buf.find(c), c) for c in THINK_CLOSERS if c in self._buf]
                if orphans and (not hits or min(orphans)[0] < min(hits)[0]):
                    idx, closer = min(orphans)
                    self._emit(out, self._buf[:idx])
                    out.append(("orphan_close", ""))
                    self._buf = self._buf[idx + len(closer):]
                    self._strip_lead = True
                    continue
                if hits:
                    idx, tag = min(hits)
                    self._emit(out, self._buf[:idx])
                    self._buf = self._buf[idx + len(tag):]
                    self._close, self._kind = self.TAGS[tag]
                    continue
                tags = list(self.TAGS) + list(THINK_CLOSERS)
            keep = 0  # hold back a possible partial tag at the end
            for tag in tags:
                for n in range(1, len(tag)):
                    if self._buf.endswith(tag[:n]):
                        keep = max(keep, n)
            self._emit(out, self._buf[: len(self._buf) - keep])
            self._buf = self._buf[len(self._buf) - keep:]
            return out

    def flush(self) -> list[tuple[str, str]]:
        if self._implicit:  # never closed: there was no thinking after all
            self._implicit = False
            self._kind = "answer"
        rest, self._buf = self._buf, ""
        return [(self._kind, rest)] if rest else []


# ------------------------------------------------------------------ turn guard
# A model that does not stop at the end of its turn starts writing the user's next
# message itself ("User: ..."), then answers that: it looks like it is arguing with
# you about things you never said. The guard cuts the reply where that starts.
END_TOKENS = ("<|im_end|>", "<|im_start|>", "<|eot_id|>", "<|start_header_id|>",
              "<end_of_turn>", "<start_of_turn>", "<|end|>", "<|user|>", "<|endoftext|>",
              "[INST]", "</s>")
_ROLE_LINE = re.compile(r"\n[ \t]*(?:User|USER|Human|HUMAN)[ \t]*:|"
                        r"\n[ \t]*#{1,3}[ \t]*(?:User|Human|Instruction|Input)\b")
_LEAD_LABEL = re.compile(r"^\s*(?:Assistant|ASSISTANT|AI)[ \t]*:[ \t]*")
_ROLE_PREFIXES = ("\nUser:", "\nUSER:", "\nHuman:", "\nHUMAN:", "\n### User",
                  "\n## User", "\n# User", "\n### Instruction", "\n### Human")
# what `stop` asks the server to cut at (servers that honour it save the tokens too)
TURN_STOPS = ["\nUser:", "\nUSER:", "\nHuman:", "\n### User", "\n### Instruction",
              "<|im_start|>", "<|im_end|>", "<|eot_id|>", "<|start_header_id|>",
              "<start_of_turn>", "<end_of_turn>", "[INST]", "<|user|>", "</s>"]


class TurnGuard:
    """Passes a reply through until the model starts writing the next turn itself."""

    def __init__(self, names: tuple[str, ...] = ()) -> None:
        self._buf = ""
        self._started = False
        self.stopped = False
        # role-play: the character you play is your turn too ("Marcus:", "**Marcus:**",
        # "MARCUS:"); a model that starts writing it is writing your part
        self._names = tuple(n for n in names if n.strip())
        self._name_line = re.compile(
            r"\n[ \t]*(?:\*\*)?(?:" + "|".join(re.escape(n) for n in self._names)
            + r")(?:\*\*)?[ \t]*(?:\*\*)?:", re.I) if self._names else None
        self._name_prefixes = tuple(p for n in self._names
                                    for p in (f"\n{n}:", f"\n**{n}", f"\n{n.upper()}:"))

    def feed(self, text: str) -> str:
        if self.stopped:
            return ""
        self._buf += text
        if not self._started:
            head = self._buf.lstrip()
            if len(head) < 11 and any(lab.startswith(head) for lab in
                                      ("Assistant:", "ASSISTANT:", "AI:")):
                return ""  # might be a "Assistant:" label: wait and see
            self._buf = _LEAD_LABEL.sub("", self._buf, count=1)
            self._started = True
        cut = [m.start() for m in [_ROLE_LINE.search(self._buf)] if m]
        if self._name_line is not None:
            cut += [m.start() for m in [self._name_line.search(self._buf)] if m]
        cut += [i for i in (self._buf.find(t) for t in END_TOKENS) if i >= 0]
        if cut:
            out = self._buf[: min(cut)]
            self._buf = ""
            self.stopped = True
            return out.rstrip()
        hold = 0  # keep back anything that could be the start of a marker
        for marker in END_TOKENS + _ROLE_PREFIXES + self._name_prefixes:
            for n in range(min(len(marker) - 1, len(self._buf)), 0, -1):
                if self._buf.endswith(marker[:n]):
                    hold = max(hold, n)
                    break
        out, self._buf = self._buf[: len(self._buf) - hold], self._buf[len(self._buf) - hold:]
        return out

    def flush(self) -> str:
        rest, self._buf = self._buf, ""
        return "" if self.stopped else rest


ThinkSplitter = TagSplitter  # older name


class SentenceChunker:
    """Collects streamed text and releases speakable pieces as soon as they end."""

    def __init__(self, max_chars: int = 220) -> None:
        self.max_chars = max_chars
        self._buf = ""

    def feed(self, text: str) -> list[str]:
        self._buf += text
        out = []
        while True:
            m = _SENTENCE_END.search(self._buf)
            if m:
                cut = m.end()
                piece, self._buf = self._buf[:cut], self._buf[cut:]
                if piece.strip():
                    out.append(piece.strip())
                continue
            if len(self._buf) >= self.max_chars:
                # no punctuation yet: break at the last space so speech can start
                space = self._buf.rfind(" ", 0, self.max_chars)
                cut = space if space > 0 else self.max_chars
                piece, self._buf = self._buf[:cut], self._buf[cut:]
                if piece.strip():
                    out.append(piece.strip())
                continue
            return out

    def flush(self) -> list[str]:
        rest, self._buf = self._buf.strip(), ""
        return [rest] if rest else []


_MD_RULES = [
    (re.compile(r"```.*?```", re.S), " (code omitted) "),
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"!\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"https?://\S+"), " a link "),
    (re.compile(r"^\s{0,3}#{1,6}\s*", re.M), ""),
    (re.compile(r"^\s*[-*+]\s+", re.M), ""),
    (re.compile(r"^\s*\d+\.\s+", re.M), ""),
    (re.compile(r"(\*\*|__|\*|_|~~)"), ""),
    (re.compile(r"\|"), " "),
    (re.compile(r"[ \t]+"), " "),
]


# a model's own control tokens written out as text: <unused22>, <|tool_call>, <tool_call|>,
# <|im_end|>, [multimodal]. A healthy model never shows them; a broken file or build does.
CONTROL_TOKEN = re.compile(r"<\|?/?[A-Za-z_]+[0-9]*\|?>|\[multimodal\]")


def looks_broken(text: str) -> bool:
    """Is this reply mostly control tokens rather than words (a broken model file, or a
    llama.cpp build that doesn't handle the model)? Decided after 60 characters."""
    body = text.strip()
    if len(body) < 60:
        return False
    junk = sum(len(m) for m in CONTROL_TOKEN.findall(body))
    return junk > 0.5 * len(body)


BROKEN_REPLY = ("The model is writing out its own internal tokens (<unused22>, <|tool_call> "
                "and the like) instead of words, so Phosphor stopped the reply and didn't "
                "read it aloud. That comes from the model file or the llama.cpp build, not "
                "from your question: try /llama update, or another download of this model "
                "(a different quantization or publisher). /raw shows exactly what came back.")


def clean_for_speech(text: str) -> str:
    """Strip markdown and other things that sound bad when read aloud."""
    text = CONTROL_TOKEN.sub(" ", text)  # never read "unused twenty-two" aloud
    for pattern, repl in _MD_RULES:
        text = pattern.sub(repl, text)
    return text.strip()
