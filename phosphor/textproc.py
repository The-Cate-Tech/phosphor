"""Text helpers: split reasoning from answers, chunk into sentences, clean for speech."""

from __future__ import annotations

import re

_SENTENCE_END = re.compile(r"([.!?;:])(\s+)|(\n\s*\n)")


class TagSplitter:
    """Separates tagged regions in a token stream: <think>...</think> becomes
    'thought', <tool_call>...</tool_call> becomes 'tool', everything else 'answer'.

    Tags can arrive split across chunks ("<thi" + "nk>"), so a short tail is held
    back until it can be classified.
    """

    TAGS = {"<think>": ("</think>", "thought"), "<tool_call>": ("</tool_call>", "tool")}

    def __init__(self) -> None:
        self._close: str | None = None  # closing tag we are inside of
        self._kind = "answer"
        self._buf = ""

    def _emit(self, out, text):
        if text:
            out.append((self._kind, text))

    def feed(self, text: str) -> list[tuple[str, str]]:
        self._buf += text
        out: list[tuple[str, str]] = []
        while True:
            if self._close:  # inside a tag: look for its end
                idx = self._buf.find(self._close)
                if idx >= 0:
                    self._emit(out, self._buf[:idx])
                    self._buf = self._buf[idx + len(self._close):]
                    self._close, self._kind = None, "answer"
                    continue
                tags = [self._close]
            else:
                hits = [(self._buf.find(t), t) for t in self.TAGS if t in self._buf]
                if hits:
                    idx, tag = min(hits)
                    self._emit(out, self._buf[:idx])
                    self._buf = self._buf[idx + len(tag):]
                    self._close, self._kind = self.TAGS[tag]
                    continue
                tags = list(self.TAGS)
            keep = 0  # hold back a possible partial tag at the end
            for tag in tags:
                for n in range(1, len(tag)):
                    if self._buf.endswith(tag[:n]):
                        keep = max(keep, n)
            self._emit(out, self._buf[: len(self._buf) - keep])
            self._buf = self._buf[len(self._buf) - keep:]
            return out

    def flush(self) -> list[tuple[str, str]]:
        rest, self._buf = self._buf, ""
        return [(self._kind, rest)] if rest else []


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


def clean_for_speech(text: str) -> str:
    """Strip markdown and other things that sound bad when read aloud."""
    for pattern, repl in _MD_RULES:
        text = pattern.sub(repl, text)
    return text.strip()
